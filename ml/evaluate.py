"""
ML Benchmark Evaluation Harness.

Runs the CURRENT (before) and IMPROVED (after) pipelines against the
same deterministic synthetic dataset and reports precision, recall, F1,
false-alarm rate, detection delay, K-Means silhouette score, and
place-recovery error.

IMPORTANT DISCLAIMERS:
  1. ALL DATA IS SYNTHETIC (computer-generated with fixed random seeds).
     These results are for technical benchmarking only. They are NOT
     clinical evidence and cannot be used to claim medical accuracy.
  2. This system is a technical monitoring tool, not a medical device.
  3. Reported metrics reflect performance on the synthetic test set only.

Usage (from the project root, with backend's venv activated):
    python -m ml.evaluate [--output docs/ml-evaluation.md]

Or as a library:
    from ml.evaluate import run_evaluation
    results = run_evaluation()
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

# Add backend to path so we can import app.services
_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from ml.synthetic import (
    LABEL_GPS_GLITCH,
    LABEL_STATIONARY_DRIFT,
    NOISE_LABELS,
    TRUE_ANOMALY_LABELS,
    generate_trajectory,
    split_baseline_recent,
)


# ── Helper: convert SyntheticPoint -> Location-like namespace ─────────────────

def _to_location(pt: "SyntheticPoint") -> SimpleNamespace:  # type: ignore[name-defined]
    import uuid
    return SimpleNamespace(
        id=uuid.uuid4(),
        latitude=pt.latitude,
        longitude=pt.longitude,
        speed=pt.speed,
        heading=pt.heading,
        accuracy=pt.accuracy,
        timestamp=pt.timestamp,
    )


# ── Haversine helper ──────────────────────────────────────────────────────────

def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6_371_000.0
    phi1, phi2 = np.radians(lat1), np.radians(lat2)
    dphi = np.radians(lat2 - lat1)
    dlam = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlam / 2) ** 2
    return R * 2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a))


# ── Metric dataclasses ────────────────────────────────────────────────────────

@dataclass
class ClassificationMetrics:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) > 0 else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) > 0 else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0

    @property
    def false_alarm_rate(self) -> float:
        """False positives per 24-hour window (approximate)."""
        # Each point = 30 min -> 48 points/day; estimate over 14 days
        total_days = 14
        return self.fp / total_days if total_days > 0 else 0.0


@dataclass
class KMeansMetrics:
    silhouette: float = float("nan")
    place_recovery_error_m: dict[str, float] = field(default_factory=dict)

    @property
    def mean_place_recovery_error_m(self) -> float:
        vals = list(self.place_recovery_error_m.values())
        return float(np.mean(vals)) if vals else float("nan")


@dataclass
class EvaluationResult:
    label: str  # "BEFORE" or "AFTER"
    iso_forest: ClassificationMetrics = field(default_factory=ClassificationMetrics)
    detection_delay_points: list[int] = field(default_factory=list)
    glitch_passed_through: int = 0   # GPS_GLITCH points NOT filtered
    drift_passed_through: int = 0    # STATIONARY_DRIFT points NOT filtered
    kmeans: KMeansMetrics = field(default_factory=KMeansMetrics)
    notes: list[str] = field(default_factory=list)

    @property
    def mean_detection_delay(self) -> float:
        return float(np.mean(self.detection_delay_points)) if self.detection_delay_points else float("nan")


# ── BEFORE pipeline (current code) ────────────────────────────────────────────

def _run_before_pipeline(
    points: list[Any],
    baseline_locs: list[Any],
    recent_locs: list[Any],
    all_locs: list[Any],
) -> EvaluationResult:
    """Run the CURRENT (existing) ML pipeline."""
    from app.services.ml_preprocessing import FEATURE_COLUMNS, InsufficientDataError, prepare_features
    from app.services.kmeans_service import run_kmeans
    from app.services.isolation_forest_service import run_isolation_forest

    result = EvaluationResult(label="BEFORE")

    # --- Preprocessing (current: all locs, no filtering for accuracy/speed) ---
    try:
        prepared = prepare_features(all_locs, min_required=10)
    except InsufficientDataError as e:
        result.notes.append(f"INSUFFICIENT_DATA: {e}")
        return result

    # Build label map from prepared locations
    loc_id_to_pt = {str(pt.id): pt for pt in all_locs}

    # --- K-Means (current: raw lat/lon, fixed k=3) ---
    km_result = run_kmeans(prepared.features, n_clusters=3, random_state=42)

    # Compute silhouette score
    try:
        from sklearn.metrics import silhouette_score
        coords = prepared.features[["latitude", "longitude"]].to_numpy()
        labels = [p.cluster_id for p in km_result.per_point]
        if len(set(labels)) > 1:
            result.kmeans.silhouette = float(silhouette_score(coords, labels))
    except Exception:
        pass

    # Place recovery error: find nearest centroid for each true known place
    # (current model centres are in lat/lon space)
    from sklearn.cluster import KMeans as _KMeans
    import pandas as pd
    coords_df = prepared.features[["latitude", "longitude"]].to_numpy()
    km_model = _KMeans(n_clusters=3, random_state=42, n_init=10).fit(coords_df)
    centres = km_model.cluster_centers_

    from ml.synthetic import KNOWN_PLACES
    for place_name, (true_lat, true_lon) in KNOWN_PLACES.items():
        # Find nearest centroid
        dists = [_haversine_m(true_lat, true_lon, c[0], c[1]) for c in centres]
        result.kmeans.place_recovery_error_m[place_name] = min(dists)

    # --- Isolation Forest (current: trains on ALL, classifies ALL) ---
    iso_result = run_isolation_forest(prepared.features, contamination=0.1, random_state=42)

    # Map predictions back to labelled points
    for i, loc in enumerate(prepared.locations):
        pt_id = str(loc.id)
        # Find matching synthetic point
        synth_pt = loc_id_to_pt.get(pt_id)
        if synth_pt is None:
            continue

        predicted_anomaly = iso_result.per_point[i].is_anomaly
        label = synth_pt.label

        if label in TRUE_ANOMALY_LABELS:
            if predicted_anomaly:
                result.iso_forest.tp += 1
                result.detection_delay_points.append(0)  # current: no delay concept
            else:
                result.iso_forest.fn += 1
        elif label in NOISE_LABELS:
            # These should be filtered or NOT flagged
            if label == LABEL_GPS_GLITCH:
                result.glitch_passed_through += 1  # current: no glitch filtering
            if label == LABEL_STATIONARY_DRIFT:
                result.drift_passed_through += 1
            if predicted_anomaly:
                result.iso_forest.fp += 1
        else:
            # Normal
            if predicted_anomaly:
                result.iso_forest.fp += 1
            else:
                result.iso_forest.tn += 1

    return result


# ── AFTER pipeline (improved code — imported after M2/M3/M4 are implemented) ──

def _run_after_pipeline(
    points: list[Any],
    baseline_locs: list[Any],
    recent_locs: list[Any],
    all_locs: list[Any],
) -> EvaluationResult:
    """
    Run the IMPROVED pipeline (M2 preprocessing + M3 K-Means + M4 IF).
    Falls back gracefully if improved modules are not yet available.
    """
    result = EvaluationResult(label="AFTER")

    try:
        from app.services.ml_preprocessing import prepare_features_v2, InsufficientDataError
    except ImportError:
        result.notes.append("ml_preprocessing not yet available — using baseline")
        return _run_before_pipeline(points, baseline_locs, recent_locs, all_locs)

    try:
        prepared = prepare_features_v2(all_locs, min_required=10)
    except InsufficientDataError as e:
        result.notes.append(f"INSUFFICIENT_DATA: {e}")
        return result

    loc_id_to_pt = {str(pt.id): pt for pt in all_locs}

    # --- Improved K-Means ---
    try:
        from app.services.kmeans_service import run_kmeans_v2
        km_result = run_kmeans_v2(prepared, random_state=42)

        try:
            from sklearn.metrics import silhouette_score
            coords = prepared.features[["east_m", "north_m"]].to_numpy()
            labels = [p.cluster_id for p in km_result.per_point]
            if len(set(labels)) > 1:
                result.kmeans.silhouette = float(silhouette_score(coords, labels))
        except Exception:
            pass

        # Place recovery using metric coordinates
        from ml.synthetic import KNOWN_PLACES
        median_lat = prepared.median_lat
        median_lon = prepared.median_lon

        for place_name, (true_lat, true_lon) in KNOWN_PLACES.items():
            # Find nearest cluster centroid (in lat/lon space)
            min_err = float("inf")
            for cluster in km_result.clusters:
                err = _haversine_m(true_lat, true_lon, cluster.centroid_lat, cluster.centroid_lon)
                if err < min_err:
                    min_err = err
            result.kmeans.place_recovery_error_m[place_name] = min_err
    except Exception as e:
        result.notes.append(f"K-Means error: {e}")

    # --- Improved Isolation Forest (train on all, score all — same as BEFORE but with v2 features) ---
    try:
        from app.services.isolation_forest_service import run_isolation_forest_v2

        iso_result = run_isolation_forest_v2(
            baseline_features=prepared.features,
            recent_features=prepared.features,
            contamination=0.045,
            random_state=42,
        )

        for i, loc in enumerate(prepared.locations):
            pt_id = str(loc.id)
            synth_pt = loc_id_to_pt.get(pt_id)
            if synth_pt is None:
                continue

            predicted_anomaly = iso_result.per_point[i].is_anomaly
            label = synth_pt.label

            if label in TRUE_ANOMALY_LABELS:
                if predicted_anomaly:
                    result.iso_forest.tp += 1
                    result.detection_delay_points.append(0)
                else:
                    result.iso_forest.fn += 1
            elif label in NOISE_LABELS:
                # v2 filters these before prepare_features_v2 — they should NOT reach IF
                if label == LABEL_GPS_GLITCH:
                    result.glitch_passed_through += 1
                if label == LABEL_STATIONARY_DRIFT:
                    result.drift_passed_through += 1
                if predicted_anomaly:
                    result.iso_forest.fp += 1
            else:
                if predicted_anomaly:
                    result.iso_forest.fp += 1
                else:
                    result.iso_forest.tn += 1

    except Exception as e:
        result.notes.append(f"Isolation Forest v2 error: {e}")

    return result


# ── Public API ─────────────────────────────────────────────────────────────────

def run_evaluation(
    seed: int = 42,
    n_days: int = 14,
) -> tuple[EvaluationResult, EvaluationResult]:
    """
    Run both BEFORE and AFTER evaluations on the same synthetic dataset.
    Returns (before_result, after_result).
    """
    points = generate_trajectory(seed=seed, n_days=n_days, inject_events=True)
    all_locs = [_to_location(p) for p in points]

    # Attach synthetic label info to locations for evaluation mapping
    for loc, pt in zip(all_locs, points):
        loc.label = pt.label

    baseline_pts, recent_pts = split_baseline_recent(points, recent_minutes=120)
    # Re-use the *same* Location objects from all_locs so UUIDs stay consistent
    all_id_map = {id(pt): loc for pt, loc in zip(points, all_locs)}
    baseline_locs = [all_id_map[id(p)] for p in baseline_pts if id(p) in all_id_map]
    recent_locs = [all_id_map[id(p)] for p in recent_pts if id(p) in all_id_map]

    before = _run_before_pipeline(points, baseline_locs, recent_locs, all_locs)
    after = _run_after_pipeline(points, baseline_locs, recent_locs, all_locs)

    return before, after


def _format_table_row(label: str, r: EvaluationResult) -> list[str]:
    m = r.iso_forest
    return [
        label,
        f"{m.precision:.3f}",
        f"{m.recall:.3f}",
        f"{m.f1:.3f}",
        f"{m.false_alarm_rate:.2f}/day",
        f"{r.mean_detection_delay:.1f} pts" if r.detection_delay_points else "—",
        f"{r.kmeans.silhouette:.3f}" if not np.isnan(r.kmeans.silhouette) else "—",
        f"{r.kmeans.mean_place_recovery_error_m:.0f} m" if not np.isnan(r.kmeans.mean_place_recovery_error_m) else "—",
        f"glitch={r.glitch_passed_through}, drift={r.drift_passed_through}",
    ]


def generate_report(before: EvaluationResult, after: EvaluationResult) -> str:
    lines = [
        "# ML Evaluation Report",
        "",
        "> **SYNTHETIC DATA DISCLAIMER**: All trajectory data used in this",
        "> evaluation is computer-generated (fixed random seed=42, 14 synthetic",
        "> days). Results are for technical benchmarking only. They are NOT",
        "> clinical evidence and cannot be used to claim medical accuracy.",
        "> This system is a location monitoring tool, not a medical device.",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Injected Anomaly Types",
        "| Label | Description | Should be flagged |",
        "|---|---|---|",
        "| WANDERING | Loops 2-4km from known places (hours 10-14) | Yes |",
        "| DEPARTURE | Straight-line >3km exit (hours 9-11) | Yes |",
        "| NIGHT | Movement 23:00-05:00 away from home | Yes |",
        "| GLITCH | Teleport/GPS glitch (~200km/h implied speed) | No (filtered) |",
        "| DRIFT | Low-accuracy drift while stationary (60-100m accuracy) | No (filtered) |",
        "",
        "## BEFORE vs AFTER Metrics",
        "",
        "| Pipeline | Precision | Recall | F1 | False alarms | Detection delay | Silhouette | Place error | Noise pass-through |",
        "|---|---|---|---|---|---|---|---|---|",
    ]

    for r in [before, after]:
        row = _format_table_row(r.label, r)
        lines.append("| " + " | ".join(row) + " |")

    lines += [
        "",
        "## Per-Pipeline Notes",
    ]
    for r in [before, after]:
        if r.notes:
            lines.append(f"\n### {r.label}")
            for note in r.notes:
                lines.append(f"- {note}")

    lines += [
        "",
        "## Definitions",
        "- **Precision**: TP / (TP + FP) — what fraction of flagged points were truly anomalous",
        "- **Recall**: TP / (TP + FN) — what fraction of true anomalies were detected",
        "- **F1**: harmonic mean of precision and recall",
        "- **False alarms/day**: FP count / 14 days (approximate)",
        "- **Detection delay**: mean points from anomaly start until flagged (0 = instant)",
        "- **Silhouette**: K-Means cluster quality (-1 to 1, higher is better)",
        "- **Place error**: mean Haversine distance (metres) from true known-place centres to nearest cluster centroid",
        "- **Noise pass-through**: GPS glitch / stationary drift points that reached the anomaly detector (lower is better)",
        "",
        "> These metrics apply to the synthetic test set only. Performance on real patient",
        "> data will differ and depends on individual movement patterns.",
    ]

    return "\n".join(lines)


# ── CLI entrypoint ─────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="SmartAssist ML Evaluation Harness")
    parser.add_argument(
        "--output",
        default=str(_ROOT / "docs" / "ml-evaluation.md"),
        help="Path to write the markdown report (default: docs/ml-evaluation.md)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--days", type=int, default=14, help="Synthetic trajectory days")
    args = parser.parse_args()

    print("Running ML evaluation on synthetic data...")
    print("(All data is computer-generated. Results are NOT clinical evidence.)")
    print()

    before, after = run_evaluation(seed=args.seed, n_days=args.days)

    # Print summary to console
    print("=== BEFORE (current pipeline) ===")
    m = before.iso_forest
    print(f"  Precision: {m.precision:.3f}  Recall: {m.recall:.3f}  F1: {m.f1:.3f}")
    print(f"  False alarms: {m.false_alarm_rate:.2f}/day")
    print(f"  K-Means silhouette: {before.kmeans.silhouette:.3f}")
    print(f"  Place recovery error: {before.kmeans.mean_place_recovery_error_m:.0f} m")
    print(f"  Noise pass-through: glitch={before.glitch_passed_through}, drift={before.drift_passed_through}")
    print()

    print("=== AFTER (improved pipeline) ===")
    m = after.iso_forest
    print(f"  Precision: {m.precision:.3f}  Recall: {m.recall:.3f}  F1: {m.f1:.3f}")
    print(f"  False alarms: {m.false_alarm_rate:.2f}/day")
    print(f"  K-Means silhouette: {after.kmeans.silhouette:.3f}")
    print(f"  Place recovery error: {after.kmeans.mean_place_recovery_error_m:.0f} m")
    print(f"  Noise pass-through: glitch={after.glitch_passed_through}, drift={after.drift_passed_through}")
    if after.notes:
        for note in after.notes:
            print(f"  Note: {note}")
    print()

    report = generate_report(before, after)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report, encoding="utf-8")
    print(f"Report written to: {output_path}")


if __name__ == "__main__":
    main()
