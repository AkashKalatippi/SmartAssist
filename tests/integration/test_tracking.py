"""
End-to-end tests for Phase 6: patient GPS tracking. Covers the
caregiver-protected tracking credential endpoints (create/revoke) and
the patient-facing location submission endpoint, plus the
authorization and GPS-validation rules around them.

Each test creates its own uniquely-emailed caregiver(s), patient(s),
and tracking credentials through the real HTTP API, and cleans
everything up explicitly — the app's own request-scoped sessions
commit within each request, so a rollback after the fact isn't
possible; cleanup is explicit DELETEs instead.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.main import app

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)

TEST_PASSWORD = "correct-horse-battery"


def _unique_email(prefix: str = "tracking-test") -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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
        json={"name": "Tracking Test Caregiver", "email": email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 201
    user_id = resp.json()["id"]

    login_resp = await client.post(
        "/api/auth/login", json={"email": email, "password": TEST_PASSWORD}
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    return {
        "email": email,
        "user_id": user_id,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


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
        "/api/patients", json={"name": "Tracking Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


@pytest_asyncio.fixture
async def caregiver_with_tracking(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        f"/api/patients/{patient_id}/tracking", headers=caregiver_with_patient["headers"]
    )
    assert resp.status_code == 201
    credential = resp.json()
    yield {**caregiver_with_patient, "credential": credential}


# --- CREDENTIAL CREATION ---


async def test_authenticated_caregiver_can_create_tracking_credential(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        f"/api/patients/{patient_id}/tracking", headers=caregiver_with_patient["headers"]
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["patient_id"] == patient_id
    assert len(body["tracking_token"]) > 20


async def test_unassigned_caregiver_cannot_create_tracking_credential(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.post(f"/api/patients/{patient_id}/tracking", headers=other["headers"])
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_unauthenticated_request_cannot_create_tracking_credential(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(f"/api/patients/{patient_id}/tracking")
    assert resp.status_code == 401


async def test_tracking_credential_is_cryptographically_random(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp1 = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    resp2 = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    token1 = resp1.json()["tracking_token"]
    token2 = resp2.json()["tracking_token"]
    assert token1 != token2
    assert len(token1) >= 32
    assert patient_id not in token1  # not derived from the patient id


async def test_raw_tracking_token_is_not_stored_in_database(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT token_hash FROM tracking_credentials WHERE patient_id = :pid"),
            {"pid": patient_id},
        )
        stored_hash = result.scalar_one()
    assert stored_hash != raw_token
    assert raw_token not in stored_hash
    assert len(stored_hash) == 64  # SHA-256 hex digest


async def test_tracking_credential_not_returned_by_patient_endpoints(client, caregiver_with_tracking):
    patient_id = caregiver_with_tracking["patient"]["id"]
    headers = caregiver_with_tracking["headers"]

    get_resp = await client.get(f"/api/patients/{patient_id}", headers=headers)
    list_resp = await client.get("/api/patients", headers=headers)

    assert "tracking_token" not in get_resp.text
    assert "tracking_token" not in list_resp.text
    assert "token_hash" not in get_resp.text


# --- CREDENTIAL REVOCATION ---


async def test_assigned_caregiver_can_revoke_tracking(client, caregiver_with_tracking):
    patient_id = caregiver_with_tracking["patient"]["id"]
    resp = await client.delete(
        f"/api/patients/{patient_id}/tracking", headers=caregiver_with_tracking["headers"]
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "revoked"


async def test_unassigned_caregiver_cannot_revoke_tracking(client, caregiver_with_tracking):
    patient_id = caregiver_with_tracking["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.delete(f"/api/patients/{patient_id}/tracking", headers=other["headers"])
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_revoked_credential_cannot_submit_location(client, caregiver_with_tracking):
    patient_id = caregiver_with_tracking["patient"]["id"]
    headers = caregiver_with_tracking["headers"]
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]

    revoke_resp = await client.delete(f"/api/patients/{patient_id}/tracking", headers=headers)
    assert revoke_resp.status_code == 200

    resp = await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": 1.0, "longitude": 1.0, "timestamp": _now_iso()},
    )
    assert resp.status_code == 401


# --- LOCATION SUBMISSION ---


async def test_valid_credential_can_submit_location(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": 12.9716,
            "longitude": 77.5946,
            "accuracy": 10.5,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 201
    assert resp.json() == {"status": "recorded"}


async def test_invalid_credential_is_rejected(client):
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": "totally-invalid-token",
            "latitude": 1.0,
            "longitude": 1.0,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 401


async def test_missing_credential_field_is_rejected(client):
    resp = await client.post(
        "/api/tracking/location",
        json={"latitude": 1.0, "longitude": 1.0, "timestamp": _now_iso()},
    )
    assert resp.status_code == 422


async def test_patient_id_field_is_rejected_from_submission_body(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "patient_id": str(uuid.uuid4()),
            "latitude": 1.0,
            "longitude": 1.0,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 422


async def test_credential_resolves_only_to_its_own_patient(client):
    caregiver_info = await _register_and_login(client)
    patient_a_id = None
    patient_b_id = None
    try:
        resp_a = await client.post(
            "/api/patients", json={"name": "Patient A"}, headers=caregiver_info["headers"]
        )
        patient_a_id = resp_a.json()["id"]
        resp_b = await client.post(
            "/api/patients", json={"name": "Patient B"}, headers=caregiver_info["headers"]
        )
        patient_b_id = resp_b.json()["id"]

        track_a = await client.post(
            f"/api/patients/{patient_a_id}/tracking", headers=caregiver_info["headers"]
        )
        token_a = track_a.json()["tracking_token"]

        submit_resp = await client.post(
            "/api/tracking/location",
            json={"tracking_token": token_a, "latitude": 5.0, "longitude": 5.0, "timestamp": _now_iso()},
        )
        assert submit_resp.status_code == 201

        async with engine.connect() as conn:
            result_a = await conn.execute(
                text("SELECT COUNT(*) FROM locations WHERE patient_id = :pid"), {"pid": patient_a_id}
            )
            result_b = await conn.execute(
                text("SELECT COUNT(*) FROM locations WHERE patient_id = :pid"), {"pid": patient_b_id}
            )
        assert result_a.scalar_one() == 1
        assert result_b.scalar_one() == 0
    finally:
        if patient_a_id:
            await _delete_patient(patient_a_id)
        if patient_b_id:
            await _delete_patient(patient_b_id)
        await _delete_user_by_email(caregiver_info["email"])


# --- GPS VALIDATION ---


async def test_valid_latitude_and_longitude_accepted(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": -33.8688,
            "longitude": 151.2093,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 201


@pytest.mark.parametrize("bad_latitude", [90.1, -90.1, 999, -999])
async def test_invalid_latitude_rejected(client, caregiver_with_tracking, bad_latitude):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": bad_latitude, "longitude": 0, "timestamp": _now_iso()},
    )
    assert resp.status_code == 422


@pytest.mark.parametrize("bad_longitude", [180.1, -180.1, 999, -999])
async def test_invalid_longitude_rejected(client, caregiver_with_tracking, bad_longitude):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": 0, "longitude": bad_longitude, "timestamp": _now_iso()},
    )
    assert resp.status_code == 422


async def test_negative_accuracy_rejected(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": 0,
            "longitude": 0,
            "accuracy": -5,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 422


async def test_malformed_timestamp_rejected(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": 0, "longitude": 0, "timestamp": "not-a-timestamp"},
    )
    assert resp.status_code == 422


async def test_naive_timestamp_without_timezone_rejected(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": 0,
            "longitude": 0,
            "timestamp": "2026-01-01T00:00:00",
        },
    )
    assert resp.status_code == 422


async def test_far_future_timestamp_rejected(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    far_future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    resp = await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": 0, "longitude": 0, "timestamp": far_future},
    )
    assert resp.status_code == 422


async def test_optional_gps_fields_can_be_omitted(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": 0, "longitude": 0, "timestamp": _now_iso()},
    )
    assert resp.status_code == 201


async def test_optional_gps_fields_stored_when_provided(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": 10,
            "longitude": 10,
            "altitude": 123.4,
            "speed": 2.5,
            "heading": 90.0,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 201

    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT altitude, speed, heading FROM locations "
                "WHERE patient_id = :pid ORDER BY timestamp DESC LIMIT 1"
            ),
            {"pid": patient_id},
        )
        row = result.one()
    assert float(row.altitude) == 123.4
    assert float(row.speed) == 2.5
    assert float(row.heading) == 90.0


# --- DATABASE ---


async def test_valid_location_is_stored_with_correct_patient_id(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": 40.7128,
            "longitude": -74.0060,
            "timestamp": _now_iso(),
        },
    )
    assert resp.status_code == 201

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT patient_id, latitude, longitude FROM locations WHERE patient_id = :pid"),
            {"pid": patient_id},
        )
        row = result.one()
    assert str(row.patient_id) == patient_id
    assert float(row.latitude) == 40.7128
    assert float(row.longitude) == -74.006


async def test_revoking_tracking_does_not_delete_location_history(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    headers = caregiver_with_tracking["headers"]

    await client.post(
        "/api/tracking/location",
        json={"tracking_token": raw_token, "latitude": 1, "longitude": 1, "timestamp": _now_iso()},
    )

    revoke_resp = await client.delete(f"/api/patients/{patient_id}/tracking", headers=headers)
    assert revoke_resp.status_code == 200

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT COUNT(*) FROM locations WHERE patient_id = :pid"), {"pid": patient_id}
        )
    assert result.scalar_one() == 1


async def test_issuing_new_credential_invalidates_previous_one(client, caregiver_with_tracking):
    patient_id = caregiver_with_tracking["patient"]["id"]
    headers = caregiver_with_tracking["headers"]
    old_token = caregiver_with_tracking["credential"]["tracking_token"]

    new_resp = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    new_token = new_resp.json()["tracking_token"]
    assert new_token != old_token

    old_submit = await client.post(
        "/api/tracking/location",
        json={"tracking_token": old_token, "latitude": 1, "longitude": 1, "timestamp": _now_iso()},
    )
    assert old_submit.status_code == 401

    new_submit = await client.post(
        "/api/tracking/location",
        json={"tracking_token": new_token, "latitude": 1, "longitude": 1, "timestamp": _now_iso()},
    )
    assert new_submit.status_code == 201


async def test_location_storage_failure_returns_controlled_error_and_rolls_back(
    caregiver_with_tracking, monkeypatch
):
    """
    Forces the commit inside tracking_service.submit_location to fail
    (via monkeypatch — not by corrupting real data) and verifies the
    service raises a controlled 500 instead of leaking a raw database
    exception, and that nothing was actually persisted.
    """
    from app.schemas.tracking import LocationSubmission
    from app.services import tracking_service

    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]

    async def _failing_commit(self):
        raise SQLAlchemyError("simulated commit failure")

    monkeypatch.setattr(AsyncSession, "commit", _failing_commit)

    async with AsyncSessionLocal() as session:
        payload = LocationSubmission(
            tracking_token=raw_token,
            latitude=1.0,
            longitude=1.0,
            timestamp=datetime.now(timezone.utc),
        )
        with pytest.raises(HTTPException) as exc_info:
            await tracking_service.submit_location(session, payload)
        assert exc_info.value.status_code == 500

    # monkeypatch is reverted automatically at the end of this test;
    # verify with a fresh, unpatched connection that nothing leaked.
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT COUNT(*) FROM locations WHERE patient_id = :pid"), {"pid": patient_id}
        )
    assert result.scalar_one() == 0
