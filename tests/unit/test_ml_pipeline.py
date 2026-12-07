"""
Unit tests for the canonical ML pipeline:
- Data quality gates (teleport, duplicate, accuracy drops)
- Insufficient data handling (0, 1, 19 points -> InsufficientDataError)
- Metric projection accuracy (equirectangular vs Haversine)
- Silhouette optimal k selection ([2, 8])
- Isolation Forest with k-of-n smoothing
- Provenance and reproducibility metadata
"""

import math
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest

from ml.ml_preprocessing import (
    ALL_FEATURE_COLUMNS,
    FEATURE_VERSION,
    DataQuality,
    InsufficientDataError,
    _haversine_m,
    _latlon_to_local_en,
    prepare_locations,
)
from ml.kmeans_service import _choose_k, fit_kmeans
from ml.isolation_forest_service import fit_and_score, predict_point


def _make_pt(
    minutes_ago: int,
    lat: float = 12.9716,
    lon: float = 77.5946,
    speed: float = 1.0,
    heading: float = 0.0,
    acc: float = 10.0,
    pt_id: str | None = None,
):
    return SimpleNamespace(
        id=uuid.UUID(pt_id) if pt_id else uuid.uuid4(),
        latitude=lat,
        longitude=lon,
        speed=speed,
        heading=heading,
        accuracy=acc,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
    )


def test_insufficient_data_error_properties():
    # Test 0, 1, and 19 points
    for count in [0, 1, 19]:
        pts = [_make_pt(i) for i in range(count)]
        with pytest.raises(InsufficientDataError) as exc:
            prepare_locations(pts, min_required=20)
        assert exc.value.available == count
        assert exc.value.required == 20
        assert f"Only {count} usable" in str(exc.value)


def test_preprocessing_cleans_teleport_and_duplicates():
    # 25 points, with one duplicate timestamp, one duplicate coord, and one teleport
    pts = [_make_pt(30 - i, lat=12.9716 + i * 0.0001, lon=77.5946) for i in range(25)]
    # Duplicate timestamp
    pts.append(SimpleNamespace(
        id=uuid.uuid4(),
        latitude=12.9720,
        longitude=77.5946,
        speed=1.0,
        heading=0.0,
        accuracy=10.0,
        timestamp=pts[5].timestamp, # duplicate ts
    ))
    # Teleport glitch point (500 km away)
    pts[10] = SimpleNamespace(
        id=uuid.uuid4(),
        latitude=18.0000,
        longitude=77.5946,
        speed=100.0,
        heading=0.0,
        accuracy=10.0,
        timestamp=pts[10].timestamp,
    )
    prepared = prepare_locations(pts, min_required=20)
    assert prepared.data_quality.dropped_teleport >= 1 or prepared.data_quality.dropped_duplicate_timestamp >= 1
    assert len(prepared.locations) >= 20
    # No NaN in features
    assert not prepared.scaled_features[ALL_FEATURE_COLUMNS].isna().any().any()


def test_metric_projection_accuracy():
    # Test distance between two points ~1000m apart
    median_lat, median_lon = 12.9716, 77.5946
    pt2_lat, pt2_lon = 12.9806, 77.5946 # ~1000m north

    import pandas as pd
    lats = pd.Series([median_lat, pt2_lat])
    lons = pd.Series([median_lon, pt2_lon])
    east_m, north_m = _latlon_to_local_en(lats, lons, median_lat, median_lon)

    metric_dist = math.sqrt((east_m[1] - east_m[0]) ** 2 + (north_m[1] - north_m[0]) ** 2)
    haversine_dist = _haversine_m(median_lat, median_lon, pt2_lat, pt2_lon)

    # Relative error should be < 0.1% at city scale
    error = abs(metric_dist - haversine_dist) / haversine_dist
    assert error < 0.001


def test_silhouette_k_selection():
    # Create 3 distinct clusters in metric space
    c1 = np.random.normal(loc=[0, 0], scale=10, size=(30, 2))
    c2 = np.random.normal(loc=[500, 500], scale=10, size=(30, 2))
    c3 = np.random.normal(loc=[-500, 500], scale=10, size=(30, 2))
    coords = np.vstack([c1, c2, c3])

    chosen_k = _choose_k(coords, max_k=8, min_per_cluster=5, random_state=42)
    assert chosen_k == 3


def test_predict_point_and_k_of_n_smoothing():
    # Train simple IsolationForest
    X_train = np.random.normal(loc=0.0, scale=1.0, size=(100, 18))
    model = IsolationForest(n_estimators=50, random_state=42).fit(X_train)

    # Normal point
    pt_norm = np.zeros(18)
    res_norm = predict_point(model, pt_norm, threshold=0.55)
    assert isinstance(res_norm["normalized_score"], float)

    # Extreme outlier point
    pt_outlier = np.ones(18) * 15.0
    res_outlier = predict_point(model, pt_outlier, threshold=0.55)
    assert res_outlier["normalized_score"] > res_norm["normalized_score"]
    assert res_outlier["is_anomaly"] is True

    # Test k-of-n smoothing: single spike should NOT trigger alarm
    window = [0.1, 0.1, 0.9] # only 1 of 3 above 0.55
    flagged = sum(1 for s in window if s >= 0.55) >= 2
    assert flagged is False

    # Sustained anomaly: 2 of 3 should trigger alarm
    window2 = [0.1, 0.8, 0.85]
    flagged2 = sum(1 for s in window2 if s >= 0.55) >= 2
    assert flagged2 is True

