"""
Fast, no-database checks for app/services/geo.py: coordinate
validation and the Haversine distance calculation. Real-world
distances are checked with a tolerance, not exact floating-point
equality — Haversine is itself an approximation (assumes a perfect
sphere) and well-known reference distances are usually rounded.
"""

import math

import pytest

from app.services.geo import (
    calculate_distance_meters,
    reject_non_finite,
    to_decimal,
    validate_latitude,
    validate_longitude,
)


def test_identical_coordinates_are_approximately_zero_meters():
    distance = calculate_distance_meters(12.9716, 77.5946, 12.9716, 77.5946)
    assert distance == pytest.approx(0.0, abs=1e-6)


def test_known_nearby_coordinates():
    """Roughly 111 km per degree of latitude at the equator-ish; one
    degree of latitude difference near the equator is close to 111km."""
    distance = calculate_distance_meters(0.0, 0.0, 1.0, 0.0)
    assert distance == pytest.approx(111_195, rel=0.01)


def test_known_larger_distance_bangalore_to_new_york():
    # Bangalore, India -> New York, USA. Well-known real-world
    # distance is approximately 13,000-13,400 km depending on source.
    distance = calculate_distance_meters(12.9716, 77.5946, 40.7128, -74.0060)
    assert distance == pytest.approx(13_370_000, rel=0.01)


def test_latitude_boundary_north_and_south_pole():
    distance = calculate_distance_meters(90.0, 0.0, -90.0, 0.0)
    # Pole to pole along a meridian is half the Earth's circumference.
    expected_half_circumference = math.pi * 6_371_000
    assert distance == pytest.approx(expected_half_circumference, rel=0.001)


def test_longitude_boundary_antimeridian_crossing():
    # 179 and -179 degrees longitude are only 2 degrees apart across
    # the antimeridian, not 358 degrees the "long way around".
    distance = calculate_distance_meters(0.0, 179.0, 0.0, -179.0)
    two_degree_distance = calculate_distance_meters(0.0, 0.0, 0.0, 2.0)
    assert distance == pytest.approx(two_degree_distance, rel=0.01)


def test_normal_global_coordinates_are_symmetric():
    a_to_b = calculate_distance_meters(51.5074, -0.1278, 48.8566, 2.3522)  # London -> Paris
    b_to_a = calculate_distance_meters(48.8566, 2.3522, 51.5074, -0.1278)
    assert a_to_b == pytest.approx(b_to_a, rel=1e-9)
    assert a_to_b == pytest.approx(343_000, rel=0.02)


# --- validation helpers ---


def test_validate_latitude_accepts_boundary_values():
    assert validate_latitude(90.0) == 90.0
    assert validate_latitude(-90.0) == -90.0


@pytest.mark.parametrize("bad_value", [90.1, -90.1, float("nan"), float("inf"), float("-inf")])
def test_validate_latitude_rejects_invalid_values(bad_value):
    with pytest.raises(ValueError):
        validate_latitude(bad_value)


def test_validate_longitude_accepts_boundary_values():
    assert validate_longitude(180.0) == 180.0
    assert validate_longitude(-180.0) == -180.0


@pytest.mark.parametrize("bad_value", [180.1, -180.1, float("nan"), float("inf")])
def test_validate_longitude_rejects_invalid_values(bad_value):
    with pytest.raises(ValueError):
        validate_longitude(bad_value)


def test_reject_non_finite_allows_normal_numbers():
    reject_non_finite(42.0, "test")  # should not raise


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_reject_non_finite_rejects_nan_and_infinity(bad_value):
    with pytest.raises(ValueError):
        reject_non_finite(bad_value, "test")


def test_to_decimal_handles_none_and_avoids_float_artifacts():
    assert to_decimal(None) is None
    assert str(to_decimal(0.1)) == "0.1"
