"""
End-to-end tests for caregiver-facing alert retrieval and status
transitions: GET /api/patients/{patient_id}/alerts and
PATCH /api/patients/{patient_id}/alerts/{alert_id}.

Alerts are never created directly by these tests via a "create alert"
endpoint (none exists) — they are produced as a real side effect of
GET /api/patients/{patient_id}/risk (the Risk Detection Engine),
exactly as they would be in production.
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


def _unique_email(prefix: str = "alert-test") -> str:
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
        json={"name": "Alert Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "Alert Fixture Patient"}, headers=caregiver["headers"]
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
    """
    Seeds a tight cluster plus one wildly-distant final point, then
    calls /risk, which reliably produces at least an
    ANOMALOUS_MOVEMENT alert (see test_risk_detection.py for the full
    reasoning). Returns the risk response body.
    """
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


async def test_unauthenticated_list_rejected(client, caregiver_with_patient):
    resp = await client.get(f"/api/patients/{caregiver_with_patient['patient']['id']}/alerts")
    assert resp.status_code == 401


async def test_unassigned_caregiver_list_rejected(client, caregiver_with_patient):
    other = await _register_and_login(client)
    try:
        resp = await client.get(
            f"/api/patients/{caregiver_with_patient['patient']['id']}/alerts",
            headers=other["headers"],
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


# --- RETRIEVAL ---


async def test_empty_alert_list_is_success(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(f"/api/patients/{patient_id}/alerts", headers=caregiver_with_patient["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["items"] == []
    assert body["returned_count"] == 0
    assert body["has_more"] is False


async def test_generated_alert_is_listed_newest_first(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _trigger_an_alert(client, patient_id, headers)

    resp = await client.get(f"/api/patients/{patient_id}/alerts", headers=headers)
    body = resp.json()
    assert body["returned_count"] > 0
    for alert in body["items"]:
        assert alert["patient_id"] == patient_id
        assert alert["status"] == "ACTIVE"
    occurred_ats = [alert["occurred_at"] for alert in body["items"]]
    assert occurred_ats == sorted(occurred_ats, reverse=True)


async def test_status_filter_narrows_results(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _trigger_an_alert(client, patient_id, headers)

    active_resp = await client.get(
        f"/api/patients/{patient_id}/alerts?status=ACTIVE", headers=headers
    )
    assert active_resp.json()["returned_count"] > 0

    resolved_resp = await client.get(
        f"/api/patients/{patient_id}/alerts?status=RESOLVED", headers=headers
    )
    assert resolved_resp.json()["returned_count"] == 0


# --- STATUS TRANSITIONS ---


async def test_acknowledge_then_resolve_alert(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    body = await _trigger_an_alert(client, patient_id, headers)
    alert_id = body["new_alerts"][0]["id"]

    ack_resp = await client.patch(
        f"/api/patients/{patient_id}/alerts/{alert_id}",
        json={"status": "ACKNOWLEDGED"},
        headers=headers,
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "ACKNOWLEDGED"

    resolve_resp = await client.patch(
        f"/api/patients/{patient_id}/alerts/{alert_id}",
        json={"status": "RESOLVED"},
        headers=headers,
    )
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["status"] == "RESOLVED"


async def test_cannot_reopen_a_resolved_alert(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    body = await _trigger_an_alert(client, patient_id, headers)
    alert_id = body["new_alerts"][0]["id"]

    await client.patch(
        f"/api/patients/{patient_id}/alerts/{alert_id}",
        json={"status": "RESOLVED"},
        headers=headers,
    )

    reopen_resp = await client.patch(
        f"/api/patients/{patient_id}/alerts/{alert_id}",
        json={"status": "ACTIVE"},
        headers=headers,
    )
    assert reopen_resp.status_code == 422

    reack_resp = await client.patch(
        f"/api/patients/{patient_id}/alerts/{alert_id}",
        json={"status": "ACKNOWLEDGED"},
        headers=headers,
    )
    assert reack_resp.status_code == 422


async def test_cannot_directly_set_active_from_active(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    body = await _trigger_an_alert(client, patient_id, headers)
    alert_id = body["new_alerts"][0]["id"]

    resp = await client.patch(
        f"/api/patients/{patient_id}/alerts/{alert_id}",
        json={"status": "ACTIVE"},
        headers=headers,
    )
    assert resp.status_code == 422


async def test_resolving_allows_a_new_alert_of_the_same_type(client, caregiver_with_patient):
    """
    De-duplication only suppresses a NEW alert while the previous one
    of the same type is still ACTIVE/ACKNOWLEDGED — once resolved, a
    still-abnormal condition legitimately produces a new one.
    """
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    first = await _trigger_an_alert(client, patient_id, headers)
    anomalous = next(a for a in first["new_alerts"] if a["alert_type"] == "ANOMALOUS_MOVEMENT")

    await client.patch(
        f"/api/patients/{patient_id}/alerts/{anomalous['id']}",
        json={"status": "RESOLVED"},
        headers=headers,
    )

    # Same abnormal condition still holds (latest point unchanged) —
    # re-evaluating now creates a fresh ANOMALOUS_MOVEMENT alert.
    second_resp = await client.get(f"/api/patients/{patient_id}/risk", headers=headers)
    second_types = {a["alert_type"] for a in second_resp.json()["new_alerts"]}
    assert "ANOMALOUS_MOVEMENT" in second_types


# --- CROSS-PATIENT / CROSS-CAREGIVER PROTECTION ---


async def test_cross_patient_alert_id_rejected(client):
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

        body = await _trigger_an_alert(client, patient_a_id, caregiver_a["headers"])
        alert_id = body["new_alerts"][0]["id"]

        # Same caregiver, but pairing patient A's alert_id with patient B's
        # patient_id in the URL must not be honored.
        resp = await client.patch(
            f"/api/patients/{patient_b_id}/alerts/{alert_id}",
            json={"status": "ACKNOWLEDGED"},
            headers=caregiver_a["headers"],
        )
        assert resp.status_code == 404
    finally:
        if patient_a_id:
            await _delete_patient(patient_a_id)
        if patient_b_id:
            await _delete_patient(patient_b_id)
        await _delete_user_by_email(caregiver_a["email"])


async def test_unassigned_caregiver_cannot_update_alert(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    body = await _trigger_an_alert(client, patient_id, headers)
    alert_id = body["new_alerts"][0]["id"]

    other = await _register_and_login(client)
    try:
        resp = await client.patch(
            f"/api/patients/{patient_id}/alerts/{alert_id}",
            json={"status": "ACKNOWLEDGED"},
            headers=other["headers"],
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])
