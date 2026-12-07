"""
End-to-end tests for caregiver-facing notification log retrieval: GET
/api/patients/{patient_id}/notifications.

Notification logs are never created directly by these tests — they
are produced as a real side effect of GET /api/patients/{patient_id}/risk
generating an alert (app/services/notification_service.py), exactly as
in production.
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

CLUSTER_LAT, CLUSTER_LON = 12.9716, 77.5946
FAR_LAT, FAR_LON = 17.9716, 77.5946


def _unique_email(prefix: str = "notif-test") -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


async def _delete_user_by_email(email: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


async def _delete_patient(patient_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM notification_logs WHERE patient_id = :pid"), {"pid": patient_id}
        )
        await conn.execute(text("DELETE FROM ml_results WHERE patient_id = :pid"), {"pid": patient_id})
        await conn.execute(text("DELETE FROM alerts WHERE patient_id = :pid"), {"pid": patient_id})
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
        json={"name": "Notification Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "Notification Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


async def _issue_tracking_token(client, patient_id, headers) -> str:
    resp = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    assert resp.status_code == 201
    return resp.json()["tracking_token"]


async def _submit_location_at(client, raw_token, timestamp, latitude, longitude):
    resp = await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": raw_token,
            "latitude": latitude,
            "longitude": longitude,
            "timestamp": timestamp.isoformat(),
        },
    )
    assert resp.status_code == 201


async def _trigger_an_alert(client, patient_id, headers) -> dict:
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    now = datetime.now(timezone.utc)
    cluster_count = settings.ml_min_locations_required - 1
    for i in range(cluster_count):
        ts = now - timedelta(minutes=(cluster_count - i))
        await _submit_location_at(
            client, raw_token, ts, CLUSTER_LAT + i * 0.0002, CLUSTER_LON + i * 0.0002
        )
    await _submit_location_at(client, raw_token, now, FAR_LAT, FAR_LON)

    risk_resp = await client.get(f"/api/patients/{patient_id}/risk", headers=headers)
    assert risk_resp.status_code == 200
    body = risk_resp.json()
    assert len(body["new_alerts"]) > 0
    return body


# --- AUTHORIZATION ---


async def test_unauthenticated_rejected(client, caregiver_with_patient):
    resp = await client.get(f"/api/patients/{caregiver_with_patient['patient']['id']}/notifications")
    assert resp.status_code == 401


async def test_unassigned_caregiver_rejected(client, caregiver_with_patient):
    other = await _register_and_login(client)
    try:
        resp = await client.get(
            f"/api/patients/{caregiver_with_patient['patient']['id']}/notifications",
            headers=other["headers"],
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


# --- RETRIEVAL ---


async def test_empty_notification_list_is_success(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(
        f"/api/patients/{patient_id}/notifications", headers=caregiver_with_patient["headers"]
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == []
    assert body["has_more"] is False


async def test_alert_generates_a_dashboard_notification_for_the_assigned_caregiver(
    client, caregiver_with_patient
):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    caregiver_email = caregiver_with_patient["email"]
    await _trigger_an_alert(client, patient_id, headers)

    resp = await client.get(f"/api/patients/{patient_id}/notifications", headers=headers)
    body = resp.json()
    assert body["returned_count"] > 0
    for log in body["items"]:
        assert log["patient_id"] == patient_id
        assert log["channel"] == "DASHBOARD"
        # Honest, not fabricated: this system never claims to have sent
        # a real email/SMS it did not actually send.
        assert log["status"] == "DELIVERED"
        assert log["recipient"] == caregiver_email
        assert log["alert_id"] is not None

    created_ats = [log["created_at"] for log in body["items"]]
    assert created_ats == sorted(created_ats, reverse=True)


async def test_notification_message_is_human_readable_and_alert_specific(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _trigger_an_alert(client, patient_id, headers)

    resp = await client.get(f"/api/patients/{patient_id}/notifications", headers=headers)
    messages = [log["message"] for log in resp.json()["items"]]
    assert any("ANOMALOUS_MOVEMENT" in message for message in messages)
