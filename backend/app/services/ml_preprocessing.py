"""
Improved ML Preprocessing (M2) for SmartAssist.

Key improvements over ml_preprocessing.py:
  1. Cleaning pipeline with auditable drop counts:
     - Sort by time, drop duplicate timestamps/coordinates (within epsilon)
     - Drop NaN/Inf coordinates
     - Drop points with accuracy > ML_MAX_ACCURACY_METERS (default 100m)
     - Drop teleport/GPS glitch points where implied speed > ML_MAX_PLAUSIBLE_SPEED_MPS (default 55 m/s)
     - Returns data_quality dict with counts per reason

  2. Metric projection: lat/lng â†’ local east/north metres (equirectangular,
     relative to median position) so K-Means distances are in metres.

  3. Engineered features:
     - Step distance (haversine), dt seconds, derived speed, speed rolling mean/std
     - Bearing from consecutive points (sin/cos), turn angle (absolute bearing change)
     - Distance to nearest safe-zone centre, signed distance to edge
     - Hour-of-day sin/cos, weekend flag, night flag
     - Stationary flag + dwell time
     - Rolling path-tortuosity (path / displacement over last N points)
     - Rolling radius of gyration

  4. Scaling with RobustScaler; feature list/version string for reproducibility.

IMPORTANT: Returns INSUFFICIENT_DATA result (never fabricated output) when
  fewer than min_required usable points remain after cleaning.

This is a purely technical data-processing module.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler

# Configuration (from env with documented defaults)
ML_MAX_ACCURACY_METERS: float = float(os.getenv("ML_MAX_ACCURACY_METERS", "100"))
ML_MAX_SPEED_MPS: float = float(os.getenv("ML_MAX_SPEED_MPS", os.getenv("ML_MAX_PLAUSIBLE_SPEED_MPS", "30.0")))
ML_MAX_PLAUSIBLE_SPEED_MPS: float = ML_MAX_SPEED_MPS
ML_STATIONARY_DRIFT_ACCURACY_METERS: float = float(os.getenv("ML_STATIONARY_DRIFT_ACCURACY_METERS", "50.0"))
ML_COORD_EPSILON_DEG: float = 1e-7  # ~1cm at equator - same-coord deduplication
ML_TIME_EPSILON_SECONDS: float = 1.0  # same-timestamp deduplication window
FEATURE_VERSION = "v2.0"

# Rolling window sizes for tortuosity / gyration
ROLLING_WINDOW_N = 5

# â”€â”€ Feature column groups â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
POSITION_FEATURES = ["east_m", "north_m"]
KINEMATIC_FEATURES = [
    "step_dist_m", "dt_sec", "derived_speed_mps",
    "speed_roll_mean", "speed_roll_std",
    "bearing_sin", "bearing_cos", "turn_angle_deg",
]
CONTEXT_FEATURES = [
    "hour_sin", "hour_cos", "night_flag", "weekend_flag",
    "stationary_flag", "dwell_time_min",
    "tortuosity", "radius_gyration_m",
]
ALL_FEATURE_COLUMNS = POSITION_FEATURES + KINEMATIC_FEATURES + CONTEXT_FEATURES

# Legacy feature columns (for backward compatibility with existing tests/code)
FEATURE_COLUMNS = ["latitude", "longitude", "speed", "heading", "accuracy"]


# â”€â”€ Exceptions â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

class InsufficientDataError(Exception):
    """
    Raised when fewer than the required number of usable location observations
    remain after cleaning. This is a normal, explicit outcome (never an HTTP
    error), indicating the patient does not yet have enough history for
    meaningful ML analysis.
    """

    def __init__(self, available: int, required: int, time_span_hours: float = 0.0):
        self.available = available
        self.required = required
        self.time_span_hours = time_span_hours
        super().__init__(
            f"Only {available} usable location(s) available ({time_span_hours:.1f} h span); "
            f"{required} required."
        )


# â”€â”€ Data structures â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

@dataclass
class DataQuality:
    """Auditable count of dropped points by reason."""
    input_count: int = 0
    dropped_duplicate_timestamp: int = 0
    dropped_duplicate_coords: int = 0
    dropped_nan_inf: int = 0
    dropped_poor_accuracy: int = 0
    dropped_stationary_drift: int = 0
    dropped_teleport: int = 0
    usable_count: int = 0

    def to_dict(self) -> dict:
        return {
            "input_count": self.input_count,
            "dropped_duplicate_timestamp": self.dropped_duplicate_timestamp,
            "dropped_duplicate_coords": self.dropped_duplicate_coords,
            "dropped_nan_inf": self.dropped_nan_inf,
            "dropped_poor_accuracy": self.dropped_poor_accuracy,
            "dropped_stationary_drift": self.dropped_stationary_drift,
            "dropped_teleport": self.dropped_teleport,
            "usable_count": self.usable_count,
        }


@dataclass
class PreparedLocationsV2:
    """
    Output of prepare_features_v2. Contains:
    - features: DataFrame with ALL_FEATURE_COLUMNS (scaled)
    - raw_features: same rows, unscaled (for interpretability)
    - locations: ORM Location objects aligned with feature rows
    - scaler: fitted RobustScaler (for inverse-transform if needed)
    - data_quality: auditable drop counts
    - feature_version: version string for reproducibility
    - median_lat/median_lon: projection reference point
    """
    features: pd.DataFrame
    raw_features: pd.DataFrame
    locations: list[Any]
    scaler: RobustScaler
    data_quality: DataQuality
    feature_version: str
    median_lat: float
    median_lon: float

    @property
    def scaled_features(self) -> pd.DataFrame:
        return self.features


# â”€â”€ Haversine helper â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
_EARTH_RADIUS_M = 6_371_000.0


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return _EARTH_RADIUS_M * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _latlon_to_local_en(
    lats: pd.Series,
    lons: pd.Series,
    median_lat: float,
    median_lon: float,
) -> tuple[pd.Series, pd.Series]:
    """
    Equirectangular projection to local east/north metres relative to
    the patient's median position. Valid at city scale (< 100 km).
    """
    dlat = lats - median_lat
    dlon = lons - median_lon
    north_m = dlat * (_EARTH_RADIUS_M * math.pi / 180)
    east_m = dlon * (_EARTH_RADIUS_M * math.pi / 180 * math.cos(math.radians(median_lat)))
    return east_m, north_m


# â”€â”€ Main preprocessing function â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def prepare_features_v2(
    locations: list[Any],
    min_required: int,
    safe_zone_centres: list[tuple[float, float, float]] | None = None,
    kmeans_centroids: list[tuple[float, float]] | None = None,
) -> PreparedLocationsV2:
    """
    Clean and engineer features from raw location observations.

    Parameters
    ----------
    locations        : List of Location ORM objects (or duck-typed equivalents
                       with .id, .latitude, .longitude, .speed, .heading,
                       .accuracy, .timestamp attributes).
    min_required     : Minimum usable rows required; raises InsufficientDataError
                       if fewer remain after cleaning.
    safe_zone_centres: List of (lat, lon, radius_m) tuples for safe-zone
                       distance features. If None, those features are 0.
    kmeans_centroids : List of (lat, lon) cluster centroid tuples. If None,
                       those features are 0.

    Returns
    -------
    PreparedLocationsV2

    Raises
    ------
    InsufficientDataError if not enough usable rows remain.
    """
    dq = DataQuality(input_count=len(locations))

    if len(locations) < min_required:
        raise InsufficientDataError(len(locations), min_required)

    # 1. Build raw DataFrame
    rows = []
    for loc in locations:
        rows.append({
            "location_id": str(loc.id),
            "latitude": float(loc.latitude),
            "longitude": float(loc.longitude),
            "speed": float(loc.speed) if loc.speed is not None else None,
            "heading": float(loc.heading) if loc.heading is not None else None,
            "accuracy": float(loc.accuracy) if loc.accuracy is not None else None,
            "timestamp": loc.timestamp,
        })
    df = pd.DataFrame(rows)

    # 2. Drop NaN/Inf in required coordinates
    before = len(df)
    coord_ok = (
        df["latitude"].notna() & df["longitude"].notna() &
        np.isfinite(df["latitude"]) & np.isfinite(df["longitude"])
    )
    df = df[coord_ok].copy()
    dq.dropped_nan_inf = before - len(df)

    # 3. Sort by timestamp (stable sort for determinism)
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)

    # 4. Drop duplicate timestamps (within epsilon)
    before = len(df)
    df["ts_sec"] = df["timestamp"].apply(lambda t: t.timestamp() if hasattr(t, "timestamp") else float("nan"))
    ts_diff = df["ts_sec"].diff().abs()
    is_dup_ts = (ts_diff < ML_TIME_EPSILON_SECONDS)
    df = df[~is_dup_ts].reset_index(drop=True)
    dq.dropped_duplicate_timestamp = before - len(df)

    # 5. Drop duplicate coordinates (within epsilon and close in time)
    before = len(df)
    lat_diff = df["latitude"].diff().abs()
    lon_diff = df["longitude"].diff().abs()
    ts_diff2 = df["ts_sec"].diff().abs()
    is_dup_coord = (lat_diff < ML_COORD_EPSILON_DEG) & (lon_diff < ML_COORD_EPSILON_DEG) & (ts_diff2 < 60)
    df = df[~is_dup_coord].reset_index(drop=True)
    dq.dropped_duplicate_coords = before - len(df)

    # 6. Drop poor-accuracy points
    before = len(df)
    acc_ok = df["accuracy"].isna() | (df["accuracy"] <= ML_MAX_ACCURACY_METERS)
    df = df[acc_ok].reset_index(drop=True)
    dq.dropped_poor_accuracy = before - len(df)

    # 6b. Drop stationary-drift points (near-zero speed with high accuracy uncertainty/jitter)
    before = len(df)
    is_drift = (df["speed"].notna()) & (df["speed"] <= 0.1) & (df["accuracy"].notna()) & (df["accuracy"] > ML_STATIONARY_DRIFT_ACCURACY_METERS)
    df = df[~is_drift].reset_index(drop=True)
    dq.dropped_stationary_drift = before - len(df)

    # 7. Drop teleport/GPS-glitch points (implied speed > ML_MAX_SPEED_MPS)
    if len(df) > 1:
        before = len(df)
        df = df.reset_index(drop=True)
        lats = df["latitude"].to_numpy()
        lons = df["longitude"].to_numpy()
        ts = df["ts_sec"].to_numpy()
        n_pts = len(df)
        teleport_indices = set()

        for i in range(1, n_pts - 1):
            dt1 = ts[i] - ts[i - 1]
            dt2 = ts[i + 1] - ts[i]
            d1 = _haversine_m(lats[i - 1], lons[i - 1], lats[i], lons[i])
            d2 = _haversine_m(lats[i], lons[i], lats[i + 1], lons[i + 1])
            d_skip = _haversine_m(lats[i - 1], lons[i - 1], lats[i + 1], lons[i + 1])
            s1 = d1 / dt1 if dt1 > 0 else 0
            s2 = d2 / dt2 if dt2 > 0 else 0
            s_skip = d_skip / (dt1 + dt2) if (dt1 + dt2) > 0 else 0
            if s1 > ML_MAX_SPEED_MPS and s2 > ML_MAX_SPEED_MPS and s_skip <= ML_MAX_SPEED_MPS:
                teleport_indices.add(i)

        if teleport_indices:
            keep_mask = [idx not in teleport_indices for idx in range(n_pts)]
            df = df[keep_mask].reset_index(drop=True)
        dq.dropped_teleport = before - len(df)

    dq.usable_count = len(df)

    if len(df) < min_required:
        time_span = 0.0
        if len(df) >= 2:
            time_span = (df["ts_sec"].iloc[-1] - df["ts_sec"].iloc[0]) / 3600
        raise InsufficientDataError(len(df), min_required, time_span)

    # 8. Compute median reference point for metric projection
    median_lat = float(df["latitude"].median())
    median_lon = float(df["longitude"].median())

    # 9. Project to local east/north metres
    df["east_m"], df["north_m"] = _latlon_to_local_en(
        df["latitude"], df["longitude"], median_lat, median_lon
    )

    # 10. Kinematic features
    df = _add_kinematic_features(df)

    # 11. Context features
    df = _add_context_features(df)

    # 12. Distance features (safe zones, K-Means)
    df = _add_distance_features(df, safe_zone_centres, kmeans_centroids)

    # 13. Fill remaining NaN from rolling windows / first-row gaps
    for col in ALL_FEATURE_COLUMNS:
        if col in df.columns:
            df[col] = df[col].fillna(0.0).replace([np.inf, -np.inf], 0.0)

    df[ALL_FEATURE_COLUMNS] = df[ALL_FEATURE_COLUMNS].astype("float64")

    # 14. Scale features
    raw_features = df[ALL_FEATURE_COLUMNS].copy()
    scaler = RobustScaler()
    scaled = scaler.fit_transform(raw_features.to_numpy())
    scaled_df = pd.DataFrame(scaled, columns=ALL_FEATURE_COLUMNS, index=df.index)

    # Retain unscaled standard columns (latitude, longitude, speed, heading, accuracy)
    # for consumers that inspect raw coordinates or check legacy features
    for c in FEATURE_COLUMNS:
        if c in df.columns:
            scaled_df[c] = df[c].to_numpy()
            raw_features[c] = df[c].to_numpy()

    # Rebuild location list aligned with cleaned rows
    loc_id_to_loc = {str(loc.id): loc for loc in locations}
    ordered_locs = [loc_id_to_loc[lid] for lid in df["location_id"] if lid in loc_id_to_loc]

    return PreparedLocationsV2(
        features=scaled_df,
        raw_features=raw_features,
        locations=ordered_locs,
        scaler=scaler,
        data_quality=dq,
        feature_version=FEATURE_VERSION,
        median_lat=median_lat,
        median_lon=median_lon,
    )


def _add_kinematic_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add step distance, dt, derived speed, rolling speed stats, bearing, turn angle."""
    n = len(df)
    lats = df["latitude"].to_numpy()
    lons = df["longitude"].to_numpy()
    ts = df["ts_sec"].to_numpy()

    step_dist = np.zeros(n)
    dt_sec = np.zeros(n)
    derived_speed = np.zeros(n)
    bearing_deg = np.zeros(n)
    turn_angle = np.zeros(n)

    for i in range(1, n):
        dt = ts[i] - ts[i - 1]
        dist = _haversine_m(lats[i - 1], lons[i - 1], lats[i], lons[i])
        step_dist[i] = dist
        dt_sec[i] = dt

        if dt > 0:
            derived_speed[i] = dist / dt
        else:
            # Fall back to reported speed
            sp = df["speed"].iloc[i]
            derived_speed[i] = float(sp) if sp is not None and not math.isnan(float(sp) if sp is not None else float("nan")) else 0.0

        # Bearing from consecutive coords (more reliable at speed than device heading)
        dlat = lats[i] - lats[i - 1]
        dlon = lons[i] - lons[i - 1]
        if abs(dlat) > 1e-9 or abs(dlon) > 1e-9:
            b = math.degrees(math.atan2(dlon, dlat)) % 360
        else:
            b = bearing_deg[i - 1]
        bearing_deg[i] = b

        # Turn angle: absolute change in bearing (0-180Â°)
        prev_b = bearing_deg[i - 1]
        diff = abs(b - prev_b)
        turn_angle[i] = min(diff, 360 - diff)

    df["step_dist_m"] = step_dist
    df["dt_sec"] = dt_sec
    df["derived_speed_mps"] = derived_speed
    df["bearing_deg"] = bearing_deg
    df["bearing_sin"] = np.sin(np.radians(bearing_deg))
    df["bearing_cos"] = np.cos(np.radians(bearing_deg))
    df["turn_angle_deg"] = turn_angle

    # Rolling speed statistics
    speed_series = pd.Series(derived_speed)
    df["speed_roll_mean"] = speed_series.rolling(ROLLING_WINDOW_N, min_periods=1).mean().to_numpy()
    df["speed_roll_std"] = speed_series.rolling(ROLLING_WINDOW_N, min_periods=1).std().fillna(0).to_numpy()

    return df


def _add_context_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add time-of-day, night, weekend, stationary, dwell time, tortuosity, gyration."""
    n = len(df)

    # Hour-of-day cyclical encoding
    def _hour(ts: Any) -> float:
        if hasattr(ts, "hour"):
            return float(ts.hour) + float(ts.minute) / 60.0
        return 0.0

    hours = np.array([_hour(t) for t in df["timestamp"]])
    df["hour_sin"] = np.sin(2 * np.pi * hours / 24)
    df["hour_cos"] = np.cos(2 * np.pi * hours / 24)

    # Night flag: 22:00â€“06:00
    df["night_flag"] = ((hours >= 22) | (hours < 6)).astype(float)

    # Weekend flag
    def _is_weekend(ts: Any) -> float:
        if hasattr(ts, "weekday"):
            return float(ts.weekday() >= 5)
        return 0.0

    df["weekend_flag"] = [_is_weekend(t) for t in df["timestamp"]]

    # Stationary flag: speed < 0.5 m/s
    df["stationary_flag"] = (df["derived_speed_mps"] < 0.5).astype(float)

    # Dwell time: consecutive stationary seconds / 60 â†’ minutes
    dwell_min = np.zeros(n)
    for i in range(1, n):
        if df["stationary_flag"].iloc[i] and df["stationary_flag"].iloc[i - 1]:
            dwell_min[i] = dwell_min[i - 1] + df["dt_sec"].iloc[i] / 60.0
        else:
            dwell_min[i] = 0.0
    df["dwell_time_min"] = dwell_min

    # Rolling tortuosity: path length / displacement over last N points
    step_dist = df["step_dist_m"].to_numpy()
    east_m = df["east_m"].to_numpy()
    north_m = df["north_m"].to_numpy()
    tortuosity = np.ones(n)

    for i in range(ROLLING_WINDOW_N, n):
        path_len = step_dist[i - ROLLING_WINDOW_N + 1:i + 1].sum()
        displacement = math.sqrt(
            (east_m[i] - east_m[i - ROLLING_WINDOW_N]) ** 2 +
            (north_m[i] - north_m[i - ROLLING_WINDOW_N]) ** 2
        )
        if displacement > 1.0:
            tortuosity[i] = path_len / displacement
        else:
            tortuosity[i] = 1.0 if path_len < 1.0 else float(path_len)

    df["tortuosity"] = tortuosity

    # Rolling radius of gyration: sqrt(mean sq distance from centroid) over last N points
    gyration = np.zeros(n)
    for i in range(ROLLING_WINDOW_N - 1, n):
        window_e = east_m[i - ROLLING_WINDOW_N + 1:i + 1]
        window_n = north_m[i - ROLLING_WINDOW_N + 1:i + 1]
        c_e, c_n = window_e.mean(), window_n.mean()
        gyration[i] = math.sqrt(((window_e - c_e) ** 2 + (window_n - c_n) ** 2).mean())

    df["radius_gyration_m"] = gyration

    return df


def _add_distance_features(
    df: pd.DataFrame,
    safe_zone_centres: list[tuple[float, float, float]] | None,
    kmeans_centroids: list[tuple[float, float]] | None,
) -> pd.DataFrame:
    """Add distance-to-nearest-safe-zone and distance-to-nearest-cluster features."""
    lats = df["latitude"].to_numpy()
    lons = df["longitude"].to_numpy()

    if safe_zone_centres:
        # Nearest safe-zone centre distance and signed distance to edge
        dist_to_zone_centre = np.full(len(df), np.inf)
        signed_dist_to_edge = np.zeros(len(df))
        for i, (lat, lon) in enumerate(zip(lats, lons)):
            for zone_lat, zone_lon, zone_radius in safe_zone_centres:
                d = _haversine_m(lat, lon, zone_lat, zone_lon)
                if d < dist_to_zone_centre[i]:
                    dist_to_zone_centre[i] = d
                    signed_dist_to_edge[i] = d - zone_radius
        df["dist_to_zone_m"] = dist_to_zone_centre
        df["signed_dist_to_zone_m"] = signed_dist_to_edge
    else:
        df["dist_to_zone_m"] = 0.0
        df["signed_dist_to_zone_m"] = 0.0

    if kmeans_centroids:
        dist_to_cluster = np.full(len(df), np.inf)
        for i, (lat, lon) in enumerate(zip(lats, lons)):
            for c_lat, c_lon in kmeans_centroids:
                d = _haversine_m(lat, lon, c_lat, c_lon)
                if d < dist_to_cluster[i]:
                    dist_to_cluster[i] = d
        df["dist_to_cluster_m"] = dist_to_cluster
    else:
        df["dist_to_cluster_m"] = 0.0

    return df


# Legacy alias
prepare_locations = prepare_features_v2
# New code should use prepare_features_v2() / PreparedLocationsV2.
# This wrapper preserves the old interface (FEATURE_COLUMNS: lat/lon/speed/
# heading/accuracy with median imputation) for unit tests and legacy callers.


@dataclass
class PreparedLocations:
    """
    Legacy output type for prepare_features().
    features: DataFrame with FEATURE_COLUMNS (lat/lon/speed/heading/accuracy).
    locations: ORM Location objects aligned with feature rows.
    """

    features: pd.DataFrame
    locations: list[Any]


def prepare_features(locations: list[Any], min_required: int) -> PreparedLocations:
    """
    Legacy preprocessing wrapper.  New code should call prepare_features_v2().

    Pipeline:
      1. Raise InsufficientDataError immediately if len(locations) < min_required.
      2. Build a DataFrame from duck-typed location objects.
      3. Drop exact duplicates (same lat, lon, timestamp).
      4. Sort chronologically (stable).
      5. Median-impute speed / heading / accuracy (0.0 when all-null).
      6. Cast FEATURE_COLUMNS to float64.
      7. Drop rows with NaN or ±Inf in any FEATURE_COLUMN.
      8. Raise InsufficientDataError again if fewer than min_required rows remain.
      9. Re-align location objects to surviving rows by location_id.
    """
    if len(locations) < min_required:
        raise InsufficientDataError(len(locations), min_required)

    rows = [
        {
            "location_id": str(loc.id) if hasattr(loc, "id") else None,
            "latitude": float(loc.latitude),
            "longitude": float(loc.longitude),
            "speed": float(loc.speed) if loc.speed is not None else None,
            "heading": float(loc.heading) if loc.heading is not None else None,
            "accuracy": float(loc.accuracy) if loc.accuracy is not None else None,
            "timestamp": loc.timestamp,
        }
        for loc in locations
    ]
    df = pd.DataFrame(rows)

    # Drop exact duplicates (same lat/lon/timestamp)
    df = df.drop_duplicates(subset=["latitude", "longitude", "timestamp"])
    # Sort chronologically
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)

    # Median imputation (0.0 when all-null so median is NaN)
    for col in ("speed", "heading", "accuracy"):
        median = df[col].median()
        df[col] = df[col].fillna(median if pd.notna(median) else 0.0)

    # Cast feature columns to float64
    df[FEATURE_COLUMNS] = df[FEATURE_COLUMNS].astype("float64")

    # Drop rows with NaN or ±Inf in any feature column
    numeric = df[FEATURE_COLUMNS].apply(pd.to_numeric, errors="coerce")
    finite_mask = numeric.replace([float("inf"), float("-inf")], pd.NA).notna().all(axis=1)
    df = df[finite_mask].reset_index(drop=True)

    if len(df) < min_required:
        raise InsufficientDataError(len(df), min_required)

    # Re-align location objects to surviving rows
    loc_id_to_loc = {str(loc.id): loc for loc in locations if hasattr(loc, "id")}
    ordered_locs = [
        loc_id_to_loc[row.location_id]
        for row in df.itertuples()
        if row.location_id in loc_id_to_loc
    ]

    return PreparedLocations(features=df[FEATURE_COLUMNS].copy(), locations=ordered_locs)

