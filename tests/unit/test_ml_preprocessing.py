"""
Fast, no-database checks for app/services/ml_preprocessing.py: cleaning,
ordering, imputation, and the insufficient-data guard. Uses a minimal
stand-in for the Location ORM model (a plain object with the same
attributes) rather than a real database row — this module never
touches the ORM's mapped columns directly, only duck-typed attributes.
"""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services.ml_preprocessing import FEATURE_COLUMNS, InsufficientDataError, prepare_features


def _make_location(offset_minutes, *, lat=12.9716, lon=77.5946, speed=1.0, heading=10.0, accuracy=5.0):
    return SimpleNamespace(
        id=uuid.uuid4(),
        latitude=lat,
        longitude=lon,
        speed=speed,
        heading=heading,
        accuracy=accuracy,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=offset_minutes),
    )


def test_raises_insufficient_data_below_minimum():
    locations = [_make_location(i) for i in range(3)]
    with pytest.raises(InsufficientDataError) as exc_info:
        prepare_features(locations, min_required=5)
    assert exc_info.value.available == 3
    assert exc_info.value.required == 5


def test_accepts_exactly_the_minimum():
    locations = [_make_location(i) for i in range(5)]
    prepared = prepare_features(locations, min_required=5)
    assert len(prepared.features) == 5
    assert len(prepared.locations) == 5


def test_sorts_chronologically_ascending():
    # Deliberately constructed out of order.
    locations = [_make_location(5), _make_location(1), _make_location(10), _make_location(3)]
    prepared = prepare_features(locations, min_required=1)
    timestamps = [location.timestamp for location in prepared.locations]
    assert timestamps == sorted(timestamps)


def test_drops_exact_duplicate_observations():
    base = _make_location(1)
    duplicate = SimpleNamespace(**vars(base))  # same lat/lon/timestamp, different id
    duplicate.id = uuid.uuid4()
    locations = [base, duplicate, _make_location(2)]
    prepared = prepare_features(locations, min_required=1)
    assert len(prepared.features) == 2


def test_imputes_nullable_fields_with_column_median_not_zero():
    locations = [
        _make_location(3, speed=10.0),
        _make_location(2, speed=None),
        _make_location(1, speed=20.0),
    ]
    prepared = prepare_features(locations, min_required=1)
    assert prepared.features["speed"].isna().sum() == 0
    # Median of [10.0, 20.0] is 15.0 — the imputed row's exact value.
    imputed_row = prepared.features[prepared.features["speed"] == 15.0]
    assert len(imputed_row) == 1


def test_imputes_all_null_column_with_zero_not_a_fabricated_value():
    locations = [_make_location(i, heading=None) for i in range(5)]
    prepared = prepare_features(locations, min_required=5)
    assert (prepared.features["heading"] == 0.0).all()


def test_never_returns_nan_or_infinity_in_features():
    locations = [_make_location(i, accuracy=None, speed=None, heading=None) for i in range(6)]
    prepared = prepare_features(locations, min_required=5)
    assert not prepared.features[FEATURE_COLUMNS].isna().any().any()
    import numpy as np

    assert np.isfinite(prepared.features[FEATURE_COLUMNS].to_numpy()).all()


def test_locations_and_features_stay_aligned_by_row_order():
    locations = [_make_location(i, lat=12.0 + i * 0.01) for i in range(5)]
    prepared = prepare_features(locations, min_required=5)
    for i, location in enumerate(prepared.locations):
        assert prepared.features.iloc[i]["latitude"] == pytest.approx(location.latitude)
