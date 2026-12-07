"""
Unit tests for hospital_service v2: deduplication, address formatting,
result building, stale origin label.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.services.hospital_service import (
    _format_address,
    _deduplicate,
    _origin_label,
    _build_result,
    _directions_google,
    _directions_osm,
)
from app.schemas.hospital import HospitalResult


def _make_hospital_result(osm_id="node/1", name="Test Hospital", lat=12.9716, lon=77.5946, dist=100.0, is_clinic=False):
    return HospitalResult(
        place_id=osm_id,
        osm_id=osm_id,
        name=name,
        latitude=lat,
        longitude=lon,
        address=None,
        distance_meters=dist,
        phone=None,
        website=None,
        opening_hours=None,
        has_emergency=False,
        is_clinic=is_clinic,
        directions_google=_directions_google(lat, lon),
        directions_osm=_directions_osm(lat, lon),
    )


# ── Address formatting ──────────────────────────────────────────────────────

def test_format_address_all_fields():
    tags = {"addr:housenumber": "42", "addr:street": "Main St", "addr:city": "Bengaluru"}
    assert _format_address(tags) == "42 Main St, Bengaluru"


def test_format_address_missing_house_number():
    tags = {"addr:street": "Park Ave", "addr:city": "Delhi"}
    result = _format_address(tags)
    assert "Park Ave" in result
    assert "Delhi" in result


def test_format_address_empty_tags_returns_none():
    assert _format_address({}) is None


def test_format_address_city_only():
    tags = {"addr:city": "Mumbai"}
    assert _format_address(tags) == "Mumbai"


# ── Deduplication ───────────────────────────────────────────────────────────

def test_deduplicate_removes_same_osm_id():
    h1 = _make_hospital_result(osm_id="node/1")
    h2 = _make_hospital_result(osm_id="node/1")
    result = _deduplicate([h1, h2])
    assert len(result) == 1


def test_deduplicate_keeps_different_ids():
    h1 = _make_hospital_result(osm_id="node/1", name="A")
    h2 = _make_hospital_result(osm_id="node/2", name="B")
    result = _deduplicate([h1, h2])
    assert len(result) == 2


def test_deduplicate_removes_same_name_within_50m():
    h1 = _make_hospital_result(osm_id="node/1", name="City Hospital", lat=12.9716, lon=77.5946)
    # ~0 meters away but different OSM id — same name, same position
    h2 = _make_hospital_result(osm_id="node/2", name="City Hospital", lat=12.9716, lon=77.5946)
    result = _deduplicate([h1, h2])
    assert len(result) == 1


def test_deduplicate_keeps_same_name_far_apart():
    h1 = _make_hospital_result(osm_id="node/1", name="City Hospital", lat=12.9716, lon=77.5946)
    # Very far away (different city)
    h2 = _make_hospital_result(osm_id="node/2", name="City Hospital", lat=28.6139, lon=77.2090)
    result = _deduplicate([h1, h2])
    assert len(result) == 2


# ── Origin label ─────────────────────────────────────────────────────────────

def test_origin_label_fresh_location():
    loc = MagicMock()
    loc.timestamp = datetime.now(timezone.utc) - timedelta(seconds=30)
    label = _origin_label(loc)
    assert label == "Current location"


def test_origin_label_stale_location():
    loc = MagicMock()
    loc.timestamp = datetime.now(timezone.utc) - timedelta(minutes=10)
    label = _origin_label(loc)
    assert "10 min ago" in label
    assert "Last known" in label


# ── Direction links ─────────────────────────────────────────────────────────

def test_directions_google_format():
    url = _directions_google(12.9716, 77.5946)
    assert "google.com/maps" in url
    assert "12.9716" in url
    assert "77.5946" in url


def test_directions_osm_format():
    url = _directions_osm(12.9716, 77.5946)
    assert "openstreetmap.org" in url


# ── Build result ─────────────────────────────────────────────────────────────

def test_build_result_node_element():
    element = {
        "type": "node",
        "id": 123,
        "lat": 12.9716,
        "lon": 77.5946,
        "tags": {
            "name": "Apollo Hospital",
            "phone": "+91-80-12345678",
            "emergency": "yes",
        },
    }
    result = _build_result(element, 12.97, 77.59, is_clinic=False)
    assert result is not None
    assert result.name == "Apollo Hospital"
    assert result.has_emergency is True
    assert result.phone == "+91-80-12345678"
    assert result.osm_id == "node/123"


def test_build_result_way_with_center():
    element = {
        "type": "way",
        "id": 456,
        "center": {"lat": 12.9800, "lon": 77.6000},
        "tags": {"name": "City Clinic", "healthcare": "clinic"},
    }
    result = _build_result(element, 12.97, 77.59, is_clinic=True)
    assert result is not None
    assert result.latitude == pytest.approx(12.9800)
    assert result.is_clinic is True


def test_build_result_no_coordinates_returns_none():
    element = {"type": "way", "id": 789, "tags": {}}
    result = _build_result(element, 12.97, 77.59, is_clinic=False)
    assert result is None


def test_build_result_unnamed_fallback():
    element = {
        "type": "node",
        "id": 999,
        "lat": 12.9716,
        "lon": 77.5946,
        "tags": {},
    }
    result = _build_result(element, 12.97, 77.59, is_clinic=False)
    assert "Unnamed" in result.name

