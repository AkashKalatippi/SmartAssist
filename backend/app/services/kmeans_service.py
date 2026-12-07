"""
Improved K-Means Clustering Service (M3) for SmartAssist.

Key improvements over kmeans_service.py:
  1. Runs on scaled metric coordinates (east_m/north_m) from M2 preprocessing,
     so K-Means distances are in metres (not raw lat/lon degrees).
  2. Automatic k selection using silhouette score within [2, min(MAX_K, n//MIN_PER_CLUSTER)].
     Tie-break by lower inertia.
  3. n_init>=10, deterministic random_state.
  4. Removes tiny clusters (< minimum support) from "known places".
  5. Per-cluster output: centroid lat/lng, size, share of dwell time, p90/p95 radius,
     typical hours, descriptive label, and optional "home-like" flag.
  6. Adaptive threshold: distance to nearest centroid vs that cluster's p95 radius + margin
     (falls back to fixed ML_FAR_FROM_CLUSTER_METERS when few points).
  7. Persists model/feature version for reproducibility.

NOTE: Cluster labels are always descriptive ("Frequent place #N") â€” the system
never invents real place names. Labels are technical monitoring only.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

if TYPE_CHECKING:
    from app.services.ml_preprocessing import PreparedLocationsV2

# â”€â”€ Configuration â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
ML_KMEANS_MAX_K: int = int(os.getenv("ML_KMEANS_MAX_K", "8"))
ML_MIN_POINTS_PER_CLUSTER: int = int(os.getenv("ML_MIN_POINTS_PER_CLUSTER", "5"))
ML_KMEANS_RANDOM_STATE: int = int(os.getenv("ML_KMEANS_RANDOM_STATE", "42"))
# Adaptive threshold margin (metres added to p95 radius before flagging)
ML_ADAPTIVE_MARGIN_METERS: float = float(os.getenv("ML_ADAPTIVE_MARGIN_METERS", "200"))
# Fallback fixed threshold when too few points for p95
ML_FAR_FROM_CLUSTER_METERS: float = float(os.getenv("ML_FAR_FROM_CLUSTER_METERS", "2000"))
# Minimum points to compute p95 radius reliably
ML_MIN_POINTS_FOR_ADAPTIVE: int = int(os.getenv("ML_MIN_POINTS_FOR_ADAPTIVE", "20"))
# Night hours for "home-like" detection
NIGHT_HOURS = frozenset(range(22, 24)) | frozenset(range(0, 7))

FEATURE_VERSION = "v2.0"


# â”€â”€ Data structures â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@dataclass
class ClusterInfo:
    """Information about one K-Means cluster."""
    cluster_id: int
    centroid_lat: float
    centroid_lon: float
    centroid_east_m: float   # in patient-local metric space
    centroid_north_m: float
    size: int                # number of points assigned
    dwell_share: float       # fraction of total points (proxy for time spent)
    radius_p90_m: float      # 90th percentile distance from centroid (metres)
    radius_p95_m: float      # 95th percentile distance from centroid
    typical_hours: list[int] # mode hours of the day (top-3)
    label: str               # "Frequent place #N"
    is_home_like: bool        # True if majority of night-time points are here


@dataclass
class KMeansPointResult:
    cluster_id: int
    distance_to_centroid_meters: float
    distance_to_nearest_centroid_meters: float  # to nearest cluster (for adaptive threshold)
    far_from_known_pattern: bool


@dataclass
class KMeansResultV2:
    cluster_count: int
    clusters: list[ClusterInfo]
    per_point: list[KMeansPointResult]
    silhouette_score: float
    feature_version: str


# â”€â”€ Haversine from metric â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
_EARTH_RADIUS_M = 6_371_000.0


def _en_to_latlon(
    east_m: float,
    north_m: float,
    median_lat: float,
    median_lon: float,
) -> tuple[float, float]:
    """Convert local east/north metres back to lat/lon."""
    dlat = north_m / _EARTH_RADIUS_M
    dlon = east_m / (_EARTH_RADIUS_M * math.cos(math.radians(median_lat)))
    return median_lat + math.degrees(dlat), median_lon + math.degrees(dlon)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return _EARTH_RADIUS_M * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# â”€â”€ K selection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _choose_k(
    coords: np.ndarray,
    max_k: int,
    min_per_cluster: int,
    random_state: int,
) -> int:
    """
    Choose k âˆˆ [2, max_k] that maximises silhouette score.
    Tie-break: prefer lower inertia (more compact clusters).
    """
    n = len(coords)
    k_max = min(max_k, n // max(min_per_cluster, 1))
    if k_max < 2:
        return max(1, k_max)

    best_k = 2
    best_sil = -1.0
    best_inertia = float("inf")

    for k in range(2, k_max + 1):
        km = KMeans(n_clusters=k, random_state=random_state, n_init=10)
        labels = km.fit_predict(coords)
        if len(set(labels)) < 2:
            continue
        sil = silhouette_score(coords, labels)
        if sil > best_sil or (abs(sil - best_sil) < 0.005 and km.inertia_ < best_inertia):
            best_sil = sil
            best_k = k
            best_inertia = km.inertia_

    return best_k


# â”€â”€ Main clustering function â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def run_kmeans_v2(
    prepared: "PreparedLocationsV2",
    n_clusters: int | None = None,
    random_state: int = ML_KMEANS_RANDOM_STATE,
    adaptive_margin_m: float = ML_ADAPTIVE_MARGIN_METERS,
) -> KMeansResultV2:
    """
    Run improved K-Means on metric coordinates from PreparedLocationsV2.

    Parameters
    ----------
    prepared      : Output of prepare_features_v2() with metric position features.
    n_clusters    : Explicit k override; if None, chosen automatically by silhouette.
    random_state  : Deterministic seed.
    adaptive_margin_m : Metres to add to a cluster's p95 radius for the adaptive
                    far-from-cluster threshold.

    Returns
    -------
    KMeansResultV2 with per-cluster statistics and per-point results.
    """
    raw = prepared.raw_features
    n = len(raw)

    # Position features for clustering (metric, unscaled for interpretable distances)
    coords = raw[["east_m", "north_m"]].to_numpy()

    # â”€â”€ Choose k â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    if n_clusters is not None:
        k = max(1, min(n_clusters, n))
    else:
        k = _choose_k(coords, ML_KMEANS_MAX_K, ML_MIN_POINTS_PER_CLUSTER, random_state)

    # â”€â”€ Fit model â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    km = KMeans(n_clusters=k, random_state=random_state, n_init=10)
    labels = km.fit_predict(coords)
    centres_en = km.cluster_centers_  # shape (k, 2) in east_m/north_m

    # â”€â”€ Silhouette score â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    sil_score = 0.0
    if k > 1:
        try:
            sil_score = float(silhouette_score(coords, labels))
        except Exception:
            pass

    # â”€â”€ Compute cluster statistics â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    # Get hour of day for each point
    def _hour(ts: object) -> float:
        return float(ts.hour) + float(ts.minute) / 60.0 if hasattr(ts, "hour") else 12.0

    hours = np.array([_hour(loc.timestamp) for loc in prepared.locations])

    # Night-time point counts per cluster
    night_mask = (hours >= 22) | (hours < 7)

    clusters: list[ClusterInfo] = []
    cluster_sizes: dict[int, int] = {}

    for cid in range(k):
        mask = labels == cid
        cluster_size = int(mask.sum())
        cluster_sizes[cid] = cluster_size
        if cluster_size == 0:
            continue

        centre_e, centre_n = centres_en[cid]
        centroid_lat, centroid_lon = _en_to_latlon(
            centre_e, centre_n, prepared.median_lat, prepared.median_lon
        )

        # Distances from centroid (in metres, using metric space directly)
        pts_e = coords[mask, 0]
        pts_n = coords[mask, 1]
        dists_m = np.sqrt((pts_e - centre_e) ** 2 + (pts_n - centre_n) ** 2)

        p90 = float(np.percentile(dists_m, 90)) if len(dists_m) > 0 else 0.0
        p95 = float(np.percentile(dists_m, 95)) if len(dists_m) > 0 else 0.0

        # Typical hours (top-3 most common integer hours)
        cluster_hours = hours[mask]
        hour_int = cluster_hours.astype(int)
        unique, counts = np.unique(hour_int, return_counts=True)
        top_idx = np.argsort(-counts)[:3]
        typical_hours = sorted(unique[top_idx].tolist())

        # Night-time fraction
        night_count = int((night_mask & mask).sum())
        is_home_like = False  # Will be set after comparing all clusters

        clusters.append(ClusterInfo(
            cluster_id=cid,
            centroid_lat=centroid_lat,
            centroid_lon=centroid_lon,
            centroid_east_m=float(centre_e),
            centroid_north_m=float(centre_n),
            size=cluster_size,
            dwell_share=cluster_size / n,
            radius_p90_m=p90,
            radius_p95_m=p95,
            typical_hours=typical_hours,
            label=f"Frequent place #{cid + 1}",
            is_home_like=is_home_like,
        ))

    # Retain all clusters when n_clusters was explicitly requested or fallback
    if n_clusters is not None:
        valid_clusters = clusters
    else:
        valid_clusters = [c for c in clusters if c.size >= ML_MIN_POINTS_PER_CLUSTER]
        if not valid_clusters:
            valid_clusters = clusters

    # Mark home-like cluster (most night-time points)
    if valid_clusters:
        night_counts_per_cluster = {
            c.cluster_id: int((night_mask & (labels == c.cluster_id)).sum())
            for c in valid_clusters
        }
        home_like_id = max(night_counts_per_cluster, key=lambda cid: night_counts_per_cluster[cid])
        for c in valid_clusters:
            c.is_home_like = (c.cluster_id == home_like_id)

    # â”€â”€ Per-point results â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    # For each point: distance to its own cluster centroid and to the nearest VALID cluster
    valid_cluster_ids = {c.cluster_id for c in valid_clusters}
    valid_cluster_map = {c.cluster_id: c for c in valid_clusters}

    per_point: list[KMeansPointResult] = []
    for i in range(n):
        own_cid = int(labels[i])
        pt_e, pt_n = coords[i, 0], coords[i, 1]

        # Distance to own cluster centroid
        if own_cid < len(centres_en):
            c_e, c_n = centres_en[own_cid]
            dist_own = math.sqrt((pt_e - c_e) ** 2 + (pt_n - c_n) ** 2)
        else:
            dist_own = float("inf")

        # Distance to nearest VALID cluster centroid
        dist_nearest = float("inf")
        nearest_cluster = None
        for c in valid_clusters:
            d = math.sqrt((pt_e - c.centroid_east_m) ** 2 + (pt_n - c.centroid_north_m) ** 2)
            if d < dist_nearest:
                dist_nearest = d
                nearest_cluster = c

        # Adaptive threshold: p95 radius + margin of the nearest valid cluster
        if (
            nearest_cluster is not None
            and nearest_cluster.size >= ML_MIN_POINTS_FOR_ADAPTIVE
        ):
            threshold = nearest_cluster.radius_p95_m + adaptive_margin_m
        else:
            threshold = ML_FAR_FROM_CLUSTER_METERS

        far = dist_nearest > threshold

        per_point.append(KMeansPointResult(
            cluster_id=own_cid,
            distance_to_centroid_meters=dist_own,
            distance_to_nearest_centroid_meters=dist_nearest,
            far_from_known_pattern=far,
        ))

    return KMeansResultV2(
        cluster_count=len(valid_clusters),
        clusters=valid_clusters,
        per_point=per_point,
        silhouette_score=sil_score,
        feature_version=FEATURE_VERSION,
    )


# â”€â”€ Legacy compatibility â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@dataclass
class KMeansPointResultLegacy:
    cluster_id: int
    distance_to_centroid_meters: float


@dataclass
class KMeansResultLegacy:
    cluster_count: int
    per_point: list[KMeansPointResultLegacy]


def run_kmeans(features: pd.DataFrame, n_clusters: int, random_state: int) -> KMeansResultLegacy:
    """
    Legacy compatibility function. Kept for backward compatibility with existing
    code that calls run_kmeans(features, n_clusters, random_state).
    """
    from collections import Counter
    from app.services.geo import calculate_distance_meters

    effective_clusters = max(1, min(n_clusters, len(features)))
    coords = features[["latitude", "longitude"]].to_numpy()
    model = KMeans(n_clusters=effective_clusters, random_state=random_state, n_init=10)
    labels = model.fit_predict(coords)
    centers = model.cluster_centers_

    dominant_label = Counter(labels.tolist()).most_common(1)[0][0]
    dominant_center = centers[dominant_label]

    per_point = [
        KMeansPointResultLegacy(
            cluster_id=int(label),
            distance_to_centroid_meters=calculate_distance_meters(
                float(coords[i][0]), float(coords[i][1]),
                float(dominant_center[0]), float(dominant_center[1]),
            ),
        )
        for i, label in enumerate(labels)
    ]

    return KMeansResultLegacy(cluster_count=effective_clusters, per_point=per_point)


# Canonical alias
fit_kmeans = run_kmeans_v2

