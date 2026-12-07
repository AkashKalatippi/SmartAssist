"""
End-to-end tests for Phase 10: the caregiver-facing location history
endpoint (GET /api/patients/{patient_id}/locations).

Each test creates its own uniquely-emailed caregiver(s), patient(s),
and location rows through the real HTTP API, and cleans everything up
explicitly — the app's own request-scoped sessions commit within each
request, so a rollback after the fact isn't possible.
"""

import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine
from app.main import app

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)

TEST_PASSWORD = "correct-horse-battery"


def _unique_email(prefix: str = "history-test") -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _iso_q(dt: datetime) -> str:
    """ISO timestamp, percent-encoded for safe use in a query string.

    A UTC-offset ISO timestamp contains a literal "+" (e.g.
    "...+00:00"); per the application/x-www-form-urlencoded convention
    that FastAPI/Starlette use to decode query strings, an unencoded
    "+" is interpreted as a space, corrupting the timestamp before it
    ever reaches the endpoint. JSON request bodies aren't affected —
    only query-string usage needs this.
    """
    return quote(dt.isoformat(), safe="")


async def _delete_user_by_email(email: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


async def _delete_patient(patient_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM notification_logs WHERE alert_id IN (SELECT id FROM alerts WHERE patient_id = :pid)"),
            {"pid": patient_id},
        )
        await conn.execute(text("DELETE FROM alerts WHERE patient_id = :pid"), {"pid": patient_id})
        await conn.execute(text("DELETE FROM safe_zones WHERE patient_id = :pid"), {"pid": patient_id})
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
        json={"name": "History Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "History Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


def _history_url(patient_id: str, query: str = "") -> str:
    return f"/api/patients/{patient_id}/locations{query}"


async def _issue_tracking_token(client, patient_id, headers):
    resp = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    assert resp.status_code == 201
    return resp.json()["tracking_token"]


async def _submit_location_at(client, raw_token, timestamp: datetime, latitude=1.0, longitude=1.0, **extra):
    payload = {
        "tracking_token": raw_token,
        "latitude": latitude,
        "longitude": longitude,
        "timestamp": _iso(timestamp),
    }
    payload.update(extra)
    resp = await client.post("/api/tracking/location", json=payload)
    assert resp.status_code == 201


async def _seed_locations(client, patient_id, headers, count=5, interval_minutes=10, **extra):
    """Submits `count` locations spaced `interval_minutes` apart, oldest
    first, ending at "now". Returns the list of timestamps used
    (oldest first)."""
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    now = datetime.now(timezone.utc)
    timestamps = [now - timedelta(minutes=interval_minutes * (count - 1 - i)) for i in range(count)]
    for i, ts in enumerate(timestamps):
        await _submit_location_at(
            client, raw_token, ts, latitude=float(i), longitude=float(i + 100), **extra
        )
    return timestamps


# --- AUTHORIZATION ---


async def test_unauthenticated_request_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_history_url(patient_id))
    assert resp.status_code == 401


async def test_assigned_caregiver_allowed(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_history_url(patient_id), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 200


async def test_unassigned_caregiver_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.get(_history_url(patient_id), headers=other["headers"])
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Patient not found."}
    finally:
        await _delete_user_by_email(other["email"])


async def test_cross_caregiver_access_denied(client):
    caregiver_a = await _register_and_login(client)
    caregiver_b = await _register_and_login(client)
    patient_id = None
    try:
        create_resp = await client.post(
            "/api/patients", json={"name": "A's Patient"}, headers=caregiver_a["headers"]
        )
        patient_id = create_resp.json()["id"]

        resp = await client.get(_history_url(patient_id), headers=caregiver_b["headers"])
        assert resp.status_code == 404
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(caregiver_a["email"])
        await _delete_user_by_email(caregiver_b["email"])


async def test_tracking_credential_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    raw_token = await _issue_tracking_token(client, patient_id, caregiver_with_patient["headers"])
    resp = await client.get(
        _history_url(patient_id), headers={"Authorization": f"Bearer {raw_token}"}
    )
    assert resp.status_code == 401


async def test_nonexistent_patient_same_privacy_behavior(client, caregiver):
    fake_id = str(uuid.uuid4())
    resp = await client.get(_history_url(fake_id), headers=caregiver["headers"])
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Patient not found."}


# --- RETRIEVAL ---


async def test_locations_returned_for_correct_patient_only(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_locations(client, patient_id, headers, count=3)

    resp = await client.get(_history_url(patient_id), headers=headers)
    body = resp.json()
    assert body["returned_count"] == 3
    assert all(item["patient_id"] == patient_id for item in body["items"])


async def test_other_patients_locations_never_returned(client):
    caregiver_a = await _register_and_login(client)
    patient_a_id = None
    patient_b_id = None
    try:
        resp_a = await client.post(
            "/api/patients", json={"name": "Patient A"}, headers=caregiver_a["headers"]
        )
        patient_a_id = resp_a.json()["id"]
        resp_b = await client.post(
            "/api/patients", json={"name": "Patient B"}, headers=caregiver_a["headers"]
        )
        patient_b_id = resp_b.json()["id"]

        await _seed_locations(client, patient_a_id, caregiver_a["headers"], count=2)
        await _seed_locations(client, patient_b_id, caregiver_a["headers"], count=2)

        resp = await client.get(_history_url(patient_a_id), headers=caregiver_a["headers"])
        body = resp.json()
        assert body["returned_count"] == 2
        assert all(item["patient_id"] == patient_a_id for item in body["items"])
    finally:
        if patient_a_id:
            await _delete_patient(patient_a_id)
        if patient_b_id:
            await _delete_patient(patient_b_id)
        await _delete_user_by_email(caregiver_a["email"])


async def test_newest_first_ordering(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    timestamps = await _seed_locations(client, patient_id, headers, count=4)  # oldest first

    resp = await client.get(_history_url(patient_id), headers=headers)
    items = resp.json()["items"]
    returned_timestamps = [datetime.fromisoformat(item["timestamp"]) for item in items]
    assert returned_timestamps == sorted(returned_timestamps, reverse=True)
    # newest submitted (last in `timestamps`) must be first in the response
    assert abs((returned_timestamps[0] - timestamps[-1]).total_seconds()) < 1


async def test_empty_history_returns_success(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_history_url(patient_id), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == []
    assert body["returned_count"] == 0
    assert body["has_more"] is False


# --- PAGINATION ---


async def test_limit_works(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_locations(client, patient_id, headers, count=5)

    resp = await client.get(_history_url(patient_id, "?limit=2"), headers=headers)
    body = resp.json()
    assert body["returned_count"] == 2
    assert body["has_more"] is True


async def test_offset_works(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_locations(client, patient_id, headers, count=5)

    page1 = (await client.get(_history_url(patient_id, "?limit=2&offset=0"), headers=headers)).json()
    page2 = (await client.get(_history_url(patient_id, "?limit=2&offset=2"), headers=headers)).json()
    ids_page1 = {item["location_id"] for item in page1["items"]}
    ids_page2 = {item["location_id"] for item in page2["items"]}
    assert ids_page1.isdisjoint(ids_page2)


async def test_maximum_limit_enforced(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp = await client.get(
        _history_url(patient_id, f"?limit={settings.location_history_max_limit + 1}"), headers=headers
    )
    assert resp.status_code == 422


async def test_negative_limit_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_history_url(patient_id, "?limit=0"), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 422


async def test_negative_offset_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_history_url(patient_id, "?offset=-1"), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 422


async def test_has_more_false_on_last_page(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_locations(client, patient_id, headers, count=3)

    resp = await client.get(_history_url(patient_id, "?limit=10"), headers=headers)
    body = resp.json()
    assert body["returned_count"] == 3
    assert body["has_more"] is False


# --- TIME FILTERING ---


async def test_start_time_filters_correctly(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    timestamps = await _seed_locations(client, patient_id, headers, count=5, interval_minutes=10)
    # keep only the newest 2 (index 3, 4)
    cutoff = timestamps[3] - timedelta(seconds=1)

    resp = await client.get(
        _history_url(patient_id, f"?start_time={_iso_q(cutoff)}"), headers=headers
    )
    assert resp.json()["returned_count"] == 2


async def test_end_time_filters_correctly(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    timestamps = await _seed_locations(client, patient_id, headers, count=5, interval_minutes=10)
    # keep only the oldest 2 (index 0, 1)
    cutoff = timestamps[1] + timedelta(seconds=1)

    resp = await client.get(
        _history_url(patient_id, f"?end_time={_iso_q(cutoff)}"), headers=headers
    )
    assert resp.json()["returned_count"] == 2


async def test_both_start_and_end_time_work_together(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    timestamps = await _seed_locations(client, patient_id, headers, count=5, interval_minutes=10)
    start = timestamps[1] - timedelta(seconds=1)
    end = timestamps[3] + timedelta(seconds=1)

    resp = await client.get(
        _history_url(patient_id, f"?start_time={_iso_q(start)}&end_time={_iso_q(end)}"),
        headers=headers,
    )
    assert resp.json()["returned_count"] == 3  # indices 1, 2, 3


async def test_start_time_after_end_time_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    now = datetime.now(timezone.utc)
    later = now + timedelta(hours=1)

    resp = await client.get(
        _history_url(patient_id, f"?start_time={_iso_q(later)}&end_time={_iso_q(now)}"),
        headers=headers,
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == "start_time must not be after end_time."


async def test_timezone_aware_timestamps_accepted(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    now = datetime.now(timezone.utc)
    resp = await client.get(
        _history_url(patient_id, f"?start_time={_iso_q(now)}"), headers=headers
    )
    assert resp.status_code == 200


async def test_naive_start_time_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp = await client.get(
        _history_url(patient_id, "?start_time=2026-01-01T00:00:00"), headers=headers
    )
    assert resp.status_code == 422


async def test_naive_end_time_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp = await client.get(
        _history_url(patient_id, "?end_time=2026-01-01T00:00:00"), headers=headers
    )
    assert resp.status_code == 422


# --- READ-ONLY / DATA INTEGRITY ---


async def test_history_endpoint_does_not_modify_records(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_locations(client, patient_id, headers, count=2)

    first_call = await client.get(_history_url(patient_id), headers=headers)
    second_call = await client.get(_history_url(patient_id), headers=headers)
    assert first_call.json() == second_call.json()


async def test_exact_coordinates_and_nullable_fields_preserved(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    now = datetime.now(timezone.utc)

    await _submit_location_at(
        client, raw_token, now, latitude=12.345678, longitude=-98.765432,
        accuracy=5.5, altitude=100.25, speed=2.5, heading=180.0,
    )
    await _submit_location_at(
        client, raw_token, now - timedelta(minutes=1), latitude=1.0, longitude=1.0,
    )

    resp = await client.get(_history_url(patient_id), headers=headers)
    items = resp.json()["items"]
    assert len(items) == 2

    full = items[0]  # newest, has all optional fields
    assert full["latitude"] == 12.345678
    assert full["longitude"] == -98.765432
    assert full["accuracy"] == 5.5
    assert full["altitude"] == 100.25
    assert full["speed"] == 2.5
    assert full["heading"] == 180.0

    sparse = items[1]  # older, no optional fields provided
    assert sparse["accuracy"] is None
    assert sparse["altitude"] is None
    assert sparse["speed"] is None
    assert sparse["heading"] is None


async def test_response_never_exposes_tracking_credential(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location_at(client, raw_token, datetime.now(timezone.utc))

    resp = await client.get(_history_url(patient_id), headers=headers)
    assert "tracking_token" not in resp.text
    assert "token_hash" not in resp.text
    assert raw_token not in resp.text
