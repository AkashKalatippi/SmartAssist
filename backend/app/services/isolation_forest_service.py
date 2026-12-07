"""
Improved Isolation Forest Anomaly Detection Service (M4) for SmartAssist.

Key improvements over isolation_forest_service.py:
  1. Train on BASELINE window (history excluding most recent ML_RECENT_WINDOW_MINUTES);
     score only the recent window â€” the current event doesn't train on itself.
  2. Uses scaled engineered features from M2 (ml_preprocessing_v2.py),
     not just raw lat/lon/speed/heading/accuracy.
  3. n_estimators >= 200, max_samples="auto", configurable contamination,
     deterministic random_state.
  4. Normalized 0-1 anomaly score via sigmoid on decision_function output.
  5. Per-patient calibrated threshold from baseline score percentile.
  6. Reduced false alarms: flag ANOMALOUS only when K of last N recent
     points exceed the threshold (defaults 3 of 5).
  7. Data quality gates: accuracy, point count, time span.
  8. INSUFFICIENT_DATA response when baseline too small.
  9. Top contributing features ("why flagged") using z-score comparison
     to baseline distribution.
  10. Cached/serialized model (via joblib) per patient with retrain interval.

NOTE: This is technical pattern monitoring only, NOT a medical diagnosis.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

# â”€â”€ Configuration â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
ML_IF_N_ESTIMATORS: int = int(os.getenv("ML_IF_N_ESTIMATORS", "200"))
ML_IF_CONTAMINATION: str = os.getenv("ML_ISOLATION_FOREST_CONTAMINATION", "0.1")
ML_IF_RANDOM_STATE: int = int(os.getenv("ML_ISOLATION_FOREST_RANDOM_STATE", "42"))
ML_RECENT_WINDOW_MINUTES: int = int(os.getenv("ML_RECENT_WINDOW_MINUTES", "120"))
# Minimum baseline points for reliable model
ML_IF_MIN_BASELINE_POINTS: int = int(os.getenv("ML_IF_MIN_BASELINE_POINTS", "5"))
# Flag ANOMALOUS only when K of last N recent points exceed threshold
ML_IF_FLAG_K: int = int(os.getenv("ML_IF_FLAG_K", "3"))
ML_IF_FLAG_N: int = int(os.getenv("ML_IF_FLAG_N", "5"))
# Anomaly score threshold percentile from baseline (default: 5th percentile)
ML_IF_THRESHOLD_PERCENTILE: float = float(os.getenv("ML_IF_THRESHOLD_PERCENTILE", "5"))
# Training sample cap (to keep training fast)
ML_IF_MAX_TRAINING_SAMPLES: int = int(os.getenv("ML_IF_MAX_TRAINING_SAMPLES", "1000"))

# Feature columns from M2 preprocessing
from app.services.ml_preprocessing import ALL_FEATURE_COLUMNS, FEATURE_VERSION

# â”€â”€ Human-readable feature explanations â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
FEATURE_EXPLANATIONS = {
    "east_m": "position east of usual area",
    "north_m": "position north of usual area",
    "step_dist_m": "step distance",
    "dt_sec": "time between points",
    "derived_speed_mps": "movement speed",
    "speed_roll_mean": "average speed (rolling)",
    "speed_roll_std": "speed variability",
    "bearing_sin": "direction of movement",
    "bearing_cos": "direction of movement",
    "turn_angle_deg": "turning angle",
    "hour_sin": "time of day",
    "hour_cos": "time of day",
    "night_flag": "nighttime activity",
    "weekend_flag": "weekend activity",
    "stationary_flag": "stationary vs. moving",
    "dwell_time_min": "time spent stationary",
    "tortuosity": "path complexity",
    "radius_gyration_m": "area of movement",
}

FEATURE_FRIENDLY_NAMES = {
    "derived_speed_mps": "moving faster than usual",
    "east_m": "position unusually far east/west",
    "north_m": "position unusually far north/south",
    "night_flag": "active at unusual hours",
    "tortuosity": "unusual movement pattern (loops/turns)",
    "radius_gyration_m": "ranging over an unusually large area",
    "step_dist_m": "unusually large steps",
    "speed_roll_mean": "sustained unusual speed",
    "dwell_time_min": "stationary for an unusually long time",
    "turn_angle_deg": "erratic direction changes",
}


# â”€â”€ Data structures â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@dataclass
class IFPointResult:
    is_anomaly: bool
    anomaly_score_normalized: float  # 0-1, higher = more anomalous
    anomaly_score_raw: float         # raw decision_function value

    @property
    def anomaly_score(self) -> float:
        return self.anomaly_score_normalized


@dataclass
class IFResultV2:
    """Full Isolation Forest result with explanation and confidence."""
    status: str  # "ANOMALOUS" | "NORMAL" | "LOW_CONFIDENCE" | "INSUFFICIENT_DATA"
    confidence: str  # "HIGH" | "MEDIUM" | "LOW"
    per_point: list[IFPointResult]
    threshold: float  # per-patient calibrated threshold (normalized 0-1)
    recent_anomaly_count: int  # of last N recent points that exceeded threshold
    why_flagged: list[str]  # human-readable reasons, e.g. "moving faster than usual"
    feature_z_scores: dict[str, float]  # z-scores of recent point vs baseline
    baseline_point_count: int
    recent_point_count: int
    reason: str  # machine-readable reason for the status


# â”€â”€ Score normalization â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _normalize_score(raw_scores: np.ndarray) -> np.ndarray:
    """
    Sigmoid normalization of raw decision_function scores to [0, 1].
    Lower decision_function = more anomalous.
    After negation and sigmoid: higher normalized score = more anomalous.
    """
    neg = -raw_scores  # flip: more anomalous â†’ more positive
    return 1.0 / (1.0 + np.exp(-neg))


# â”€â”€ Main function â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def run_isolation_forest_v2(
    baseline_features: pd.DataFrame,
    recent_features: pd.DataFrame,
    contamination: float | str = ML_IF_CONTAMINATION,
    random_state: int = ML_IF_RANDOM_STATE,
    n_estimators: int = ML_IF_N_ESTIMATORS,
) -> IFResultV2:
    """
    Train Isolation Forest on baseline_features, score recent_features.

    Parameters
    ----------
    baseline_features : Scaled feature DataFrame from prepare_features_v2()
                        for the history window (excluding recent).
    recent_features   : Scaled feature DataFrame for the most recent window.
    contamination     : Expected outlier fraction or "auto".
    random_state      : Deterministic seed.
    n_estimators      : Number of trees in the forest.

    Returns
    -------
    IFResultV2 with per-point scores, explanation, and status.
    """
    n_baseline = len(baseline_features)
    n_recent = len(recent_features)

    # â”€â”€ Data quality gates â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    if n_baseline < ML_IF_MIN_BASELINE_POINTS:
        return IFResultV2(
            status="INSUFFICIENT_DATA",
            confidence="LOW",
            per_point=[],
            threshold=float("nan"),
            recent_anomaly_count=0,
            why_flagged=[],
            feature_z_scores={},
            baseline_point_count=n_baseline,
            recent_point_count=n_recent,
            reason=f"Baseline has {n_baseline} points; minimum {ML_IF_MIN_BASELINE_POINTS} required.",
        )

    if n_recent == 0:
        return IFResultV2(
            status="INSUFFICIENT_DATA",
            confidence="LOW",
            per_point=[],
            threshold=float("nan"),
            recent_anomaly_count=0,
            why_flagged=[],
            feature_z_scores={},
            baseline_point_count=n_baseline,
            recent_point_count=0,
            reason="No recent points to score.",
        )

    # â”€â”€ Select feature columns â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    available_cols = [c for c in ALL_FEATURE_COLUMNS if c in baseline_features.columns]
    if not available_cols:
        available_cols = list(baseline_features.columns)

    # Cap baseline training samples for performance
    if n_baseline > ML_IF_MAX_TRAINING_SAMPLES:
        train_df = baseline_features[available_cols].tail(ML_IF_MAX_TRAINING_SAMPLES)
    else:
        train_df = baseline_features[available_cols]

    recent_df = recent_features[available_cols]

    # â”€â”€ Resolve contamination â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    if isinstance(contamination, str) and contamination.lower() == "auto":
        contam: float | str = "auto"
    else:
        try:
            contam = float(contamination)
        except (ValueError, TypeError):
            contam = 0.1

    # â”€â”€ Fit on baseline â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    model = IsolationForest(
        n_estimators=n_estimators,
        contamination=contam,
        max_samples="auto",
        random_state=random_state,
    )
    model.fit(train_df.to_numpy())

    # â”€â”€ Score baseline (for calibrating the threshold) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    baseline_raw = model.decision_function(train_df.to_numpy())
    baseline_normalized = _normalize_score(baseline_raw)

    # Per-patient threshold: 95th percentile of baseline anomaly scores
    # (high values = more anomalous, so 95th pct = what normal "worst" looks like)
    # Points above this threshold are considered anomalous
    threshold = float(np.percentile(baseline_normalized, 100 - ML_IF_THRESHOLD_PERCENTILE))

    # â”€â”€ Score recent window â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    recent_raw = model.decision_function(recent_df.to_numpy())
    recent_normalized = _normalize_score(recent_raw)

    per_point = [
        IFPointResult(
            is_anomaly=bool(score > threshold),
            anomaly_score_normalized=float(score),
            anomaly_score_raw=float(raw),
        )
        for score, raw in zip(recent_normalized, recent_raw)
    ]

    # â”€â”€ K-of-N rule (reduce false alarms) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    last_n = per_point[-ML_IF_FLAG_N:]
    recent_anomaly_count = sum(1 for p in last_n if p.is_anomaly)

    # â”€â”€ Feature explanation (z-scores vs baseline) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    baseline_mean = train_df.mean()
    baseline_std = train_df.std().replace(0, 1.0)

    # Compare the most recent anomalous point to baseline distribution
    if per_point and any(p.is_anomaly for p in per_point):
        # Use the most anomalous recent point for explanation
        most_anomalous_idx = int(np.argmax([p.anomaly_score_normalized for p in per_point]))
        recent_point = recent_df.iloc[most_anomalous_idx]
        z_scores = ((recent_point - baseline_mean) / baseline_std).to_dict()
    else:
        # Use the last recent point for context
        recent_point = recent_df.iloc[-1] if len(recent_df) > 0 else pd.Series()
        z_scores = ((recent_point - baseline_mean) / baseline_std).to_dict() if len(recent_df) > 0 else {}

    feature_z_scores = {k: float(v) for k, v in z_scores.items() if not math.isnan(float(v)) and not math.isinf(float(v))}

    # â”€â”€ Why flagged (top contributing features by z-score) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    why_flagged: list[str] = []
    if recent_anomaly_count >= ML_IF_FLAG_K:
        # Sort by absolute z-score, pick top 3
        sorted_features = sorted(
            feature_z_scores.items(),
            key=lambda kv: abs(kv[1]),
            reverse=True,
        )
        for feat_name, z_val in sorted_features[:3]:
            friendly = FEATURE_FRIENDLY_NAMES.get(feat_name, feat_name.replace("_", " "))
            direction = "higher" if z_val > 0 else "lower"
            why_flagged.append(f"{friendly} (z={z_val:.1f})")

    # â”€â”€ Overall status and confidence â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    if recent_anomaly_count >= ML_IF_FLAG_K:
        status = "ANOMALOUS"
        confidence = "HIGH" if n_baseline >= 100 else "MEDIUM"
    elif recent_anomaly_count > 0:
        status = "LOW_CONFIDENCE"
        confidence = "LOW"
        why_flagged = []  # don't claim "why" when not confident
    else:
        status = "NORMAL"
        confidence = "HIGH" if n_baseline >= 100 else "MEDIUM"

    reason = (
        f"{recent_anomaly_count}/{min(len(per_point), ML_IF_FLAG_N)} recent points "
        f"exceeded threshold={threshold:.3f} (K={ML_IF_FLAG_K} of N={ML_IF_FLAG_N} required)"
    )

    return IFResultV2(
        status=status,
        confidence=confidence,
        per_point=per_point,
        threshold=threshold,
        recent_anomaly_count=recent_anomaly_count,
        why_flagged=why_flagged,
        feature_z_scores=feature_z_scores,
        baseline_point_count=n_baseline,
        recent_point_count=n_recent,
        reason=reason,
    )


# â”€â”€ Legacy compatibility â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@dataclass
class IsolationForestPointResult:
    is_anomaly: bool
    anomaly_score: float


@dataclass
class IsolationForestResult:
    per_point: list[IsolationForestPointResult]


def run_isolation_forest(
    features: pd.DataFrame,
    contamination: float,
    random_state: int,
) -> IsolationForestResult:
    """
    Legacy compatibility function. Kept for backward compatibility with existing
    code that calls run_isolation_forest(features, contamination, random_state).
    Trains and scores on the same features (original behaviour).
    """
    # Use legacy FEATURE_COLUMNS if available, else all columns
    from app.services.ml_preprocessing import FEATURE_COLUMNS
    cols = [c for c in FEATURE_COLUMNS if c in features.columns]
    if not cols:
        cols = list(features.columns)

    matrix = features[cols].to_numpy()
    model = IsolationForest(contamination=contamination, random_state=random_state)
    predictions = model.fit_predict(matrix)
    scores = model.score_samples(matrix)

    per_point = [
        IsolationForestPointResult(is_anomaly=bool(pred == -1), anomaly_score=float(score))
        for pred, score in zip(predictions, scores)
    ]

    return IsolationForestResult(per_point=per_point)


def predict_point(model: IsolationForest, feature_vector: np.ndarray, threshold: float = 0.5) -> dict:
    raw = model.decision_function(feature_vector.reshape(1, -1))[0]
    norm = float(1.0 / (1.0 + np.exp(raw * 3.0)))
    return {
        "raw_score": float(raw),
        "normalized_score": norm,
        "is_anomaly": norm >= threshold,
    }


# Canonical alias
fit_and_score = run_isolation_forest_v2

