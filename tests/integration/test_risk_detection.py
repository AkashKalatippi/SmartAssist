"""
End-to-end tests for the Risk Detection Engine: GET
/api/patients/{patient_id}/risk. Combines K-Means, Isolation Forest,
geofence status, and location freshness into one risk level, and
creates de-duplicated alerts/notifications as a side effect.

Each test creates its own uniquely-emailed caregiver(s), patient(s),
and location rows through the real HTTP API, and cleans everything up
explicitly.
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

# A tight cluster of points a few meters apart (Bangalore-ish), used as
# "the patient's normal movement area" throughout.
CLUSTER_LAT, CLUSTER_LON = 12.9716, 77.5946
# Roughly 550km away — clearly outside any plausible normal-movement
# cluster, and clearly outside any nearby safe zone.
FAR_LAT, FAR_LON = 17.9716, 77.5946


def _unique_email(prefix: str = "risk-test") -> str:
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
        json={"name": "Risk Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "Risk Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


def _risk_url(patient_id: str) -> str:
    return f"/api/patients/{patient_id}/risk"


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


async def _seed_cluster(client, patient_id, headers, count, *, end_time=None, jitter=0.0002):
    """Seeds `count` locations, oldest first, tightly clustered around
    CLUSTER_LAT/CLUSTER_LON, ending at `end_time` (default: now)."""
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    end_time = end_time or datetime.now(timezone.utc)
    for i in range(count):
        ts = end_time - timedelta(minutes=(count - 1 - i))
        await _submit_location_at(
            client, raw_token, ts, CLUSTER_LAT + i * jitter, CLUSTER_LON + i * jitter
        )
    return raw_token


# --- AUTHORIZATION ---


async def test_unauthenticated_request_rejected(client, caregiver_with_patient):
    resp = await client.get(_risk_url(caregiver_with_patient["patient"]["id"]))
    assert resp.status_code == 401


async def test_unassigned_caregiver_rejected(client, caregiver_with_patient):
    other = await _register_and_login(client)
    try:
        resp = await client.get(
            _risk_url(caregiver_with_patient["patient"]["id"]), headers=other["headers"]
        )
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Patient not found."}
    finally:
        await _delete_user_by_email(other["email"])


async def test_nonexistent_patient_same_privacy_behavior(client, caregiver):
    resp = await client.get(_risk_url(str(uuid.uuid4())), headers=caregiver["headers"])
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Patient not found."}


# --- ML STATUS / INSUFFICIENT DATA ---


async def test_no_location_at_all_is_normal_with_insufficient_data(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_risk_url(patient_id), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["ml_status"] == "INSUFFICIENT_DATA"
    assert body["tracking_status"] == "NEVER_REPORTED"
    assert body["geofence_status"] == "NO_LOCATION"
    assert body["risk_level"] == "NORMAL"
    assert body["risk_score"] == 0
    assert body["risk_factors"] == []
    assert body["new_alerts"] == []


async def test_below_minimum_locations_still_insufficient_data(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    below_minimum = max(1, settings.ml_min_locations_required - 1)
    await _seed_cluster(client, patient_id, headers, below_minimum)

    resp = await client.get(_risk_url(patient_id), headers=headers)
    body = resp.json()
    assert body["ml_status"] == "INSUFFICIENT_DATA"
    assert body["tracking_status"] == "ACTIVE"
    assert body["kmeans"] is None
    assert body["isolation_forest"] is None


# --- ML OK / STRUCTURE ---


async def test_sufficient_data_produces_ml_ok_structure(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_cluster(client, patient_id, headers, settings.ml_min_locations_required)

    resp = await client.get(_risk_url(patient_id), headers=headers)
    body = resp.json()
    assert body["ml_status"] == "OK"
    assert body["ml_locations_used"] >= settings.ml_min_locations_required
    assert isinstance(body["kmeans"]["cluster_id"], int)
    assert 2 <= body["kmeans"]["cluster_count"] <= min(settings.ml_kmeans_clusters, body["ml_locations_used"])
    assert isinstance(body["isolation_forest"]["is_anomaly"], bool)
    assert isinstance(body["isolation_forest"]["anomaly_score"], float)


# --- ANOMALY / ALERTS ---


async def test_clear_movement_anomaly_is_flagged_and_creates_alerts(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    now = datetime.now(timezone.utc)

    cluster_count = settings.ml_min_locations_required - 1
    raw_token = await _seed_cluster(
        client, patient_id, headers, cluster_count, end_time=now - timedelta(minutes=1)
    )
    # The newest location is far from the whole cluster.
    await _submit_location_at(client, raw_token, now, FAR_LAT, FAR_LON)

    resp = await client.get(_risk_url(patient_id), headers=headers)
    body = resp.json()

    assert body["ml_status"] == "OK"
    assert body["isolation_forest"]["is_anomaly"] is True
    assert "ANOMALOUS_MOVEMENT" in body["risk_factors"]
    assert body["kmeans"]["far_from_known_pattern"] is True
    assert "FAR_FROM_KNOWN_PATTERN" in body["risk_factors"]

    expected_score = settings.risk_weight_anomalous_movement + settings.risk_weight_far_from_cluster
    assert body["risk_score"] == expected_score
    expected_level = (
        "HIGH" if expected_score >= settings.risk_threshold_high
        else "WARNING" if expected_score >= settings.risk_threshold_warning
        else "NORMAL"
    )
    assert body["risk_level"] == expected_level

    new_alert_types = {alert["alert_type"] for alert in body["new_alerts"]}
    assert "ANOMALOUS_MOVEMENT" in new_alert_types
    if expected_level == "HIGH":
        assert "HIGH_RISK" in new_alert_types

    # The alert(s) are retrievable via the alerts list too.
    alerts_resp = await client.get(f"/api/patients/{patient_id}/alerts", headers=headers)
    alert_types_listed = {alert["alert_type"] for alert in alerts_resp.json()["items"]}
    assert new_alert_types.issubset(alert_types_listed)


async def test_repeated_evaluation_does_not_duplicate_alerts(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    now = datetime.now(timezone.utc)

    cluster_count = settings.ml_min_locations_required - 1
    raw_token = await _seed_cluster(
        client, patient_id, headers, cluster_count, end_time=now - timedelta(minutes=1)
    )
    await _submit_location_at(client, raw_token, now, FAR_LAT, FAR_LON)

    first = await client.get(_risk_url(patient_id), headers=headers)
    first_alert_count = len(first.json()["new_alerts"])
    assert first_alert_count > 0

    second = await client.get(_risk_url(patient_id), headers=headers)
    assert second.json()["new_alerts"] == []

    alerts_resp = await client.get(f"/api/patients/{patient_id}/alerts", headers=headers)
    assert alerts_resp.json()["returned_count"] == first_alert_count


# --- GEOFENCE CONTRIBUTION ---


async def test_outside_safe_zone_contributes_to_risk_and_creates_alert(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]

    zone_resp = await client.post(
        f"/api/patients/{patient_id}/safe-zones",
        json={"name": "Home", "latitude": FAR_LAT, "longitude": FAR_LON, "radius_meters": 100},
        headers=headers,
    )
    assert zone_resp.status_code == 201

    await _seed_cluster(client, patient_id, headers, settings.ml_min_locations_required)

    resp = await client.get(_risk_url(patient_id), headers=headers)
    body = resp.json()
    assert body["geofence_status"] == "OUTSIDE"
    assert "OUTSIDE_SAFE_ZONE" in body["risk_factors"]
    assert body["risk_score"] >= settings.risk_weight_outside_safe_zone

    new_alert_types = {alert["alert_type"] for alert in body["new_alerts"]}
    assert "GEOFENCE_EXIT" in new_alert_types


# --- STALE LOCATION CONTRIBUTION ---


async def test_stale_location_contributes_to_risk(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    stale_time = datetime.now(timezone.utc) - timedelta(
        seconds=settings.location_stale_after_seconds * 5
    )
    await _seed_cluster(
        client, patient_id, headers, settings.ml_min_locations_required, end_time=stale_time
    )

    resp = await client.get(_risk_url(patient_id), headers=headers)
    body = resp.json()
    assert body["tracking_status"] == "STALE"
    assert "STALE_LOCATION" in body["risk_factors"]
    assert body["risk_score"] >= settings.risk_weight_stale_location


# --- ML RESULT PERSISTENCE ---


async def test_ml_result_persisted_once_per_location(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _seed_cluster(client, patient_id, headers, settings.ml_min_locations_required)

    await client.get(_risk_url(patient_id), headers=headers)
    await client.get(_risk_url(patient_id), headers=headers)

    async with engine.begin() as conn:
        result = await conn.execute(
            text("SELECT algorithm, COUNT(*) FROM ml_results WHERE patient_id = :pid GROUP BY algorithm"),
            {"pid": patient_id},
        )
        counts = {row[0]: row[1] for row in result}

    assert counts.get("KMEANS") == 1
    assert counts.get("ISOLATION_FOREST") == 1


# --- PRIVACY ---


async def test_response_never_exposes_tracking_credential(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    raw_token = await _seed_cluster(client, patient_id, headers, settings.ml_min_locations_required)

    resp = await client.get(_risk_url(patient_id), headers=headers)
    assert "tracking_token" not in resp.text
    assert "token_hash" not in resp.text
    assert raw_token not in resp.text
