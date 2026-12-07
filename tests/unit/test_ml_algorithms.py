"""
Fast, no-database checks for app/services/kmeans_service.py and
app/services/isolation_forest_service.py: determinism, clamping
behavior, and correct identification of a clear, synthetic outlier.
"""

import pandas as pd
import pytest

from app.services.isolation_forest_service import run_isolation_forest
from app.services.kmeans_service import run_kmeans
from app.services.ml_preprocessing import FEATURE_COLUMNS

# A tight cluster (Bangalore-ish) plus one clearly distant point
# (roughly 550km away) — the same shape that caught a real bug in
# run_kmeans (see docs/ml-risk-detection.md: distance must be measured
# from the DOMINANT cluster, not a point's own assigned cluster).
_CLUSTER_ROWS = [
    {"latitude": 12.9716 + i * 0.0002, "longitude": 77.5946 + i * 0.0002, "speed": 1.0, "heading": 0.0, "accuracy": 5.0}
    for i in range(9)
]
_OUTLIER_ROW = {"latitude": 17.9716, "longitude": 77.5946, "speed": 1.0, "heading": 0.0, "accuracy": 5.0}


def _dataframe_with_outlier():
    return pd.DataFrame(_CLUSTER_ROWS + [_OUTLIER_ROW])


def test_kmeans_is_deterministic_for_the_same_input():
    df = _dataframe_with_outlier()
    first = run_kmeans(df, n_clusters=3, random_state=42)
    second = run_kmeans(df, n_clusters=3, random_state=42)
    assert [p.cluster_id for p in first.per_point] == [p.cluster_id for p in second.per_point]
    assert [p.distance_to_centroid_meters for p in first.per_point] == pytest.approx(
        [p.distance_to_centroid_meters for p in second.per_point]
    )


def test_kmeans_clamps_cluster_count_to_available_samples():
    df = pd.DataFrame(_CLUSTER_ROWS[:2])  # only 2 rows
    result = run_kmeans(df, n_clusters=10, random_state=42)
    assert result.cluster_count == 2


def test_kmeans_flags_outlier_as_far_from_dominant_cluster():
    df = _dataframe_with_outlier()
    result = run_kmeans(df, n_clusters=3, random_state=42)
    outlier_result = result.per_point[-1]
    tight_cluster_result = result.per_point[0]

    assert outlier_result.distance_to_centroid_meters > 2000
    assert tight_cluster_result.distance_to_centroid_meters < 2000


def test_isolation_forest_is_deterministic_for_the_same_input():
    df = _dataframe_with_outlier()
    first = run_isolation_forest(df, contamination=0.1, random_state=42)
    second = run_isolation_forest(df, contamination=0.1, random_state=42)
    assert [p.is_anomaly for p in first.per_point] == [p.is_anomaly for p in second.per_point]
    assert [p.anomaly_score for p in first.per_point] == pytest.approx(
        [p.anomaly_score for p in second.per_point]
    )


def test_isolation_forest_flags_the_clear_outlier():
    df = _dataframe_with_outlier()
    result = run_isolation_forest(df, contamination=0.1, random_state=42)
    outlier_result = result.per_point[-1]
    assert outlier_result.is_anomaly is True
    # The outlier's score must be the lowest (most anomalous) of all.
    scores = [p.anomaly_score for p in result.per_point]
    assert outlier_result.anomaly_score == min(scores)


def test_isolation_forest_output_length_matches_input_length():
    df = _dataframe_with_outlier()
    result = run_isolation_forest(df, contamination=0.1, random_state=42)
    assert len(result.per_point) == len(df)
    for point in result.per_point:
        assert isinstance(point.is_anomaly, bool)
        assert isinstance(point.anomaly_score, float)


def test_isolation_forest_uses_all_feature_columns():
    # A row that's only anomalous in a non-lat/lon feature (very high
    # speed) must still be detectable — confirms speed/heading/accuracy
    # genuinely participate in the model, not just latitude/longitude.
    rows = [
        {"latitude": 12.9716, "longitude": 77.5946, "speed": 1.0, "heading": 0.0, "accuracy": 5.0}
        for _ in range(9)
    ]
    rows.append({"latitude": 12.9716, "longitude": 77.5946, "speed": 500.0, "heading": 0.0, "accuracy": 5.0})
    df = pd.DataFrame(rows)
    assert list(df.columns) == FEATURE_COLUMNS

    result = run_isolation_forest(df, contamination=0.1, random_state=42)
    assert result.per_point[-1].is_anomaly is True
