"""
End-to-end tests for Phase 7: the caregiver-facing latest-location /
tracking-status endpoint (GET /api/patients/{patient_id}/location/latest).

Each test creates its own uniquely-emailed caregiver(s), patient(s),
and location rows through the real HTTP API (or, for freshness edge
cases, via a direct backdated UPDATE), and cleans everything up
explicitly — the app's own request-scoped sessions commit within each
request, so a rollback after the fact isn't possible.
"""

import uuid
from datetime import datetime, timedelta, timezone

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


def _unique_email(prefix: str = "rt-test") -> str:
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


async def _backdate_location(location_id: str, seconds_ago: float) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE locations SET timestamp = :ts WHERE id = :id"),
            {
                "ts": datetime.now(timezone.utc) - timedelta(seconds=seconds_ago),
                "id": location_id,
            },
        )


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
        json={"name": "Realtime Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "Realtime Fixture Patient"}, headers=caregiver["headers"]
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


async def _submit_location(client, raw_token, latitude=1.0, longitude=1.0, **extra):
    payload = {"tracking_token": raw_token, "latitude": latitude, "longitude": longitude, "timestamp": _now_iso()}
    payload.update(extra)
    resp = await client.post("/api/tracking/location", json=payload)
    assert resp.status_code == 201
    return resp


def _latest_location_url(patient_id: str) -> str:
    return f"/api/patients/{patient_id}/location/latest"


# --- NO LOCATION YET ---


async def test_patient_with_no_location_reports_never_reported(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "NEVER_REPORTED"
    assert body["latest_location"] is None
    assert body["last_seen_at"] is None
    assert body["location_age_seconds"] is None
    assert body["patient_id"] == patient_id


async def test_never_reported_response_exposes_no_database_internals(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_patient["headers"])
    text_body = resp.text
    assert "token" not in text_body.lower()
    assert "sql" not in text_body.lower()
    assert "traceback" not in text_body.lower()


# --- LATEST LOCATION ---


async def test_assigned_caregiver_can_retrieve_latest_location(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    await _submit_location(client, raw_token, latitude=12.34, longitude=56.78, accuracy=9.5)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ACTIVE"
    assert body["patient_id"] == patient_id
    location = body["latest_location"]
    assert location["patient_id"] == patient_id
    assert location["latitude"] == 12.34
    assert location["longitude"] == 56.78
    assert location["accuracy"] == 9.5
    assert "location_id" in location
    assert body["last_seen_at"] == location["timestamp"]
    assert body["location_age_seconds"] >= 0


async def test_latest_location_is_the_newest_timestamp_not_the_newest_insert(
    client, caregiver_with_tracking
):
    """
    Submits an older-timestamped location AFTER a newer-timestamped
    one (out-of-order arrival) and confirms the endpoint still returns
    the location with the latest *timestamp*, not simply the most
    recently inserted row.
    """
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]

    newer_ts = datetime.now(timezone.utc).isoformat()
    await _submit_location(client, raw_token, latitude=10.0, longitude=10.0, timestamp=newer_ts)

    older_ts = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    await _submit_location(client, raw_token, latitude=20.0, longitude=20.0, timestamp=older_ts)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert resp.status_code == 200
    location = resp.json()["latest_location"]
    assert location["latitude"] == 10.0
    assert location["longitude"] == 10.0


async def test_response_contains_all_expected_fields(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    await _submit_location(
        client, raw_token, latitude=1, longitude=1, altitude=100.0, speed=2.5, heading=180.0
    )

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    body = resp.json()
    assert set(body.keys()) == {
        "patient_id",
        "status",
        "latest_location",
        "last_seen_at",
        "location_age_seconds",
    }
    location_keys = set(body["latest_location"].keys())
    assert location_keys == {
        "location_id",
        "patient_id",
        "latitude",
        "longitude",
        "accuracy",
        "altitude",
        "speed",
        "heading",
        "timestamp",
        "battery_level",
        "is_charging",
        "is_heartbeat",
        "transport_mode",
    }
    assert body["latest_location"]["altitude"] == 100.0
    assert body["latest_location"]["speed"] == 2.5
    assert body["latest_location"]["heading"] == 180.0


# --- AUTHORIZATION ---


async def test_unauthenticated_request_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_latest_location_url(patient_id))
    assert resp.status_code == 401


async def test_unassigned_caregiver_denied(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.get(_latest_location_url(patient_id), headers=other["headers"])
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_nonexistent_and_unassigned_patient_return_identical_response(
    client, caregiver_with_patient
):
    real_patient_id = caregiver_with_patient["patient"]["id"]
    fake_id = str(uuid.uuid4())
    other = await _register_and_login(client)
    try:
        real_resp = await client.get(_latest_location_url(real_patient_id), headers=other["headers"])
        fake_resp = await client.get(_latest_location_url(fake_id), headers=other["headers"])
        assert real_resp.status_code == fake_resp.status_code == 404
        assert real_resp.json() == fake_resp.json()
    finally:
        await _delete_user_by_email(other["email"])


async def test_caregiver_cannot_access_another_caregivers_patient_location(client):
    caregiver_a = await _register_and_login(client)
    caregiver_b = await _register_and_login(client)
    patient_id = None
    try:
        create_resp = await client.post(
            "/api/patients", json={"name": "Belongs To A"}, headers=caregiver_a["headers"]
        )
        patient_id = create_resp.json()["id"]

        track_resp = await client.post(
            f"/api/patients/{patient_id}/tracking", headers=caregiver_a["headers"]
        )
        raw_token = track_resp.json()["tracking_token"]
        await _submit_location(client, raw_token)

        resp_a = await client.get(_latest_location_url(patient_id), headers=caregiver_a["headers"])
        resp_b = await client.get(_latest_location_url(patient_id), headers=caregiver_b["headers"])

        assert resp_a.status_code == 200
        assert resp_b.status_code == 404
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(caregiver_a["email"])
        await _delete_user_by_email(caregiver_b["email"])


# --- CREDENTIAL ISOLATION ---


async def test_latest_location_endpoint_does_not_require_tracking_token(
    client, caregiver_with_tracking
):
    """The caregiver endpoint takes no tracking_token at all — only the JWT."""
    patient_id = caregiver_with_tracking["patient"]["id"]
    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert resp.status_code == 200  # succeeds with JWT alone, no tracking_token involved


async def test_tracking_credential_cannot_authenticate_to_caregiver_endpoint(
    client, caregiver_with_tracking
):
    """A patient's tracking token used as a Bearer JWT must be rejected —
    the two authentication systems never cross."""
    patient_id = caregiver_with_tracking["patient"]["id"]
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    resp = await client.get(
        _latest_location_url(patient_id), headers={"Authorization": f"Bearer {raw_token}"}
    )
    assert resp.status_code == 401


async def test_response_never_exposes_token_or_hash(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    await _submit_location(client, raw_token)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert "tracking_token" not in resp.text
    assert "token_hash" not in resp.text
    assert raw_token not in resp.text


# --- FRESHNESS ---


async def test_recent_location_is_active(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    await _submit_location(client, raw_token)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert resp.json()["status"] == "ACTIVE"


async def test_old_location_is_stale(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    submit_resp = await _submit_location(client, raw_token)

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT id FROM locations WHERE patient_id = :pid ORDER BY timestamp DESC LIMIT 1"),
            {"pid": patient_id},
        )
        location_id = result.scalar_one()

    await _backdate_location(
        str(location_id), seconds_ago=settings.location_stale_after_seconds + 60
    )

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    body = resp.json()
    assert body["status"] == "STALE"
    assert body["location_age_seconds"] > settings.location_stale_after_seconds


async def test_no_location_is_never_reported(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_patient["headers"])
    assert resp.json()["status"] == "NEVER_REPORTED"


async def test_threshold_boundary_just_inside_is_active(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    await _submit_location(client, raw_token)

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT id FROM locations WHERE patient_id = :pid ORDER BY timestamp DESC LIMIT 1"),
            {"pid": patient_id},
        )
        location_id = result.scalar_one()

    await _backdate_location(str(location_id), seconds_ago=settings.location_stale_after_seconds - 5)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert resp.json()["status"] == "ACTIVE"


async def test_threshold_boundary_just_outside_is_stale(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    await _submit_location(client, raw_token)

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT id FROM locations WHERE patient_id = :pid ORDER BY timestamp DESC LIMIT 1"),
            {"pid": patient_id},
        )
        location_id = result.scalar_one()

    await _backdate_location(str(location_id), seconds_ago=settings.location_stale_after_seconds + 5)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    assert resp.json()["status"] == "STALE"


async def test_location_age_is_computed_in_utc(client, caregiver_with_tracking):
    """
    Submits a location whose timestamp is a few seconds in the past
    (well within tolerance) and confirms the reported age is small and
    non-negative — this only holds if both the stored timestamp and
    the server's "now" are consistently UTC; a naive/local-time mixup
    would show up as a wildly wrong (often huge or negative) age.
    """
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]
    ts = (datetime.now(timezone.utc) - timedelta(seconds=3)).isoformat()
    await _submit_location(client, raw_token, timestamp=ts)

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    age = resp.json()["location_age_seconds"]
    assert 0 <= age < 30


# --- DATABASE ---


async def test_query_returns_only_the_single_latest_record(client, caregiver_with_tracking):
    raw_token = caregiver_with_tracking["credential"]["tracking_token"]
    patient_id = caregiver_with_tracking["patient"]["id"]

    for i in range(5):
        ts = (datetime.now(timezone.utc) - timedelta(minutes=5 - i)).isoformat()
        await _submit_location(client, raw_token, latitude=float(i), longitude=float(i), timestamp=ts)

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT COUNT(*) FROM locations WHERE patient_id = :pid"), {"pid": patient_id}
        )
        total_rows = result.scalar_one()
    assert total_rows == 5  # all 5 were actually stored

    resp = await client.get(_latest_location_url(patient_id), headers=caregiver_with_tracking["headers"])
    body = resp.json()
    # The endpoint's response contains exactly one location object,
    # and it is the one with the newest timestamp (i == 4).
    assert body["latest_location"]["latitude"] == 4.0
    assert body["latest_location"]["longitude"] == 4.0
