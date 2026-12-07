"""
End-to-end tests for the caregiver-facing hospital finder: GET
/api/patients/{patient_id}/hospitals/nearby.

Backed by OpenStreetMap's Overpass API — no API key, billing account,
or restriction configuration of any kind is required (see
docs/hospital-finder.md for why Google Places was replaced with this).
This suite never makes a real network call: every test that needs
provider data monkeypatches
app.services.hospital_service._fetch_nearby_hospitals_from_overpass
directly.
"""

import uuid
from datetime import datetime, timezone

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine
from app.main import app
from app.services import hospital_service

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)

TEST_PASSWORD = "correct-horse-battery"
PATIENT_LAT, PATIENT_LON = 12.9716, 77.5946


def _unique_email(prefix: str = "hospital-test") -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


async def _delete_user_by_email(email: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


async def _delete_patient(patient_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM locations WHERE patient_id = :pid"), {"pid": patient_id})
        await conn.execute(
            text("DELETE FROM tracking_credentials WHERE patient_id = :pid"), {"pid": patient_id}
        )
        await conn.execute(
            text("DELETE FROM patient_caregivers WHERE patient_id = :pid"), {"pid": patient_id}
        )
        await conn.execute(text("DELETE FROM patients WHERE id = :pid"), {"pid": patient_id})


@pytest_asyncio.fixture
async def client():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


async def _register_and_login(client: AsyncClient, email: str | None = None) -> dict:
    email = email or _unique_email()
    resp = await client.post(
        "/api/auth/register",
        json={"name": "Hospital Test Caregiver", "email": email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 201
    login_resp = await client.post(
        "/api/auth/login", json={"email": email, "password": TEST_PASSWORD}
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]
    return {"email": email, "token": token, "headers": {"Authorization": f"Bearer {token}"}}


@pytest_asyncio.fixture
async def caregiver(client):
    info = await _register_and_login(client)
    try:
        yield info
    finally:
        await _delete_user_by_email(info["email"])


@pytest_asyncio.fixture
async def caregiver_with_patient(client, caregiver):
    resp = await client.post(
        "/api/patients", json={"name": "Hospital Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


def _url(patient_id: str) -> str:
    return f"/api/patients/{patient_id}/hospitals/nearby"


async def _seed_one_location(client, patient_id, headers):
    token_resp = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    raw_token = token_resp.json()["tracking_token"]
    await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": PATIENT_LAT,
            "longitude": PATIENT_LON,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )


# --- AUTHORIZATION ---


async def test_unauthenticated_rejected(client, caregiver_with_patient):
    resp = await client.get(_url(caregiver_with_patient["patient"]["id"]))
    assert resp.status_code == 401


async def test_unassigned_caregiver_rejected(client, caregiver_with_patient):
    other = await _register_and_login(client)
    try:
        resp = await client.get(
            _url(caregiver_with_patient["patient"]["id"]), headers=other["headers"]
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


# --- NO LOCATION ---


async def test_no_location_status_when_patient_has_none(client, caregiver_with_patient):
    resp = await client.get(
        _url(caregiver_with_patient["patient"]["id"]), headers=caregiver_with_patient["headers"]
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "NO_LOCATION"
    assert body["hospitals"] == []
    assert body["search_radius_meters"] == settings.hospital_search_radius_meters


# --- OK / PARSING (Overpass call mocked; never a real network request) ---


async def test_ok_status_returns_parsed_hospitals_sorted_by_distance(
    client, caregiver_with_patient, monkeypatch
):
    async def fake_fetch(latitude, longitude, radius_meters):
        return [
            {
                "type": "node",
                "id": 111,
                "lat": latitude + 0.05,
                "lon": longitude + 0.05,
                "tags": {"name": "Far Hospital", "addr:street": "Far Away Rd"},
            },
            {
                "type": "way",
                "id": 222,
                "center": {"lat": latitude + 0.001, "lon": longitude + 0.001},
                "tags": {
                    "name": "Near General Hospital",
                    "addr:housenumber": "123",
                    "addr:street": "Test St",
                    "addr:city": "Testville",
                },
            },
            {
                # Malformed entry (no coordinates/center) — must be
                # skipped, never fabricated into a fake hospital.
                "type": "node",
                "id": 333,
                "tags": {"name": "Broken Entry Hospital"},
            },
        ]

    monkeypatch.setattr(hospital_service, "_fetch_nearby_hospitals_from_overpass", fake_fetch)

    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_one_location(client, patient_id, headers)

    resp = await client.get(_url(patient_id), headers=headers)
    body = resp.json()
    assert body["status"] == "OK"
    assert len(body["hospitals"]) == 2
    assert body["hospitals"][0]["name"] == "Near General Hospital"
    assert body["hospitals"][0]["distance_meters"] < body["hospitals"][1]["distance_meters"]
    assert body["hospitals"][0]["address"] == "123 Test St, Testville"
    # OSM has no rating/open-now data source — never fabricated.
    assert body["hospitals"][0]["rating"] is None
    assert body["hospitals"][0]["open_now"] is None


async def test_ok_status_with_zero_results_is_not_an_error(client, caregiver_with_patient, monkeypatch):
    async def fake_fetch_empty(latitude, longitude, radius_meters):
        return []

    monkeypatch.setattr(hospital_service, "_fetch_nearby_hospitals_from_overpass", fake_fetch_empty)

    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_one_location(client, patient_id, headers)

    resp = await client.get(_url(patient_id), headers=headers)
    body = resp.json()
    assert resp.status_code == 200
    assert body["status"] == "OK"
    assert body["hospitals"] == []


async def test_provider_error_status_when_overpass_fails(client, caregiver_with_patient, monkeypatch):
    async def fake_fetch_raises(latitude, longitude, radius_meters):
        raise hospital_service.HospitalProviderError("HTTP 500")

    monkeypatch.setattr(hospital_service, "_fetch_nearby_hospitals_from_overpass", fake_fetch_raises)

    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_one_location(client, patient_id, headers)

    resp = await client.get(_url(patient_id), headers=headers)
    body = resp.json()
    assert resp.status_code == 200
    assert body["status"] == "PROVIDER_ERROR"
    assert body["hospitals"] == []
