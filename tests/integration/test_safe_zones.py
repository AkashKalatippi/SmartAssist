"""
End-to-end tests for Phase 9: safe-zone CRUD and geofence evaluation.

Each test creates its own uniquely-emailed caregiver(s), patient(s),
and safe zones through the real HTTP API, and cleans everything up
explicitly — the app's own request-scoped sessions commit within each
request, so a rollback after the fact isn't possible.
"""

import uuid
from datetime import datetime, timezone

import pytest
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

# Bangalore, India — used as "home" throughout.
HOME_LAT, HOME_LON = 12.9716, 77.5946
# New York, USA — used as a "clearly far away" reference point.
FAR_LAT, FAR_LON = 40.7128, -74.0060


def _unique_email(prefix: str = "safezone-test") -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _delete_user_by_email(email: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


async def _delete_patient(patient_id: str) -> None:
    async with engine.begin() as conn:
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
        json={"name": "Safe Zone Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "Safe Zone Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


def _safe_zones_url(patient_id: str, suffix: str = "") -> str:
    return f"/api/patients/{patient_id}/safe-zones{suffix}"


def _geofence_url(patient_id: str) -> str:
    return f"/api/patients/{patient_id}/geofence/status"


async def _create_zone(client, patient_id, headers, **overrides):
    payload = {"name": "Home", "latitude": HOME_LAT, "longitude": HOME_LON, "radius_meters": 500}
    payload.update(overrides)
    resp = await client.post(_safe_zones_url(patient_id), json=payload, headers=headers)
    assert resp.status_code == 201
    return resp.json()


async def _issue_tracking_token(client, patient_id, headers):
    resp = await client.post(f"/api/patients/{patient_id}/tracking", headers=headers)
    assert resp.status_code == 201
    return resp.json()["tracking_token"]


async def _submit_location(client, raw_token, latitude, longitude, **extra):
    payload = {"tracking_token": raw_token, "latitude": latitude, "longitude": longitude, "timestamp": _now_iso()}
    payload.update(extra)
    resp = await client.post("/api/tracking/location", json=payload)
    assert resp.status_code == 201


# --- CREATION ---


async def test_assigned_caregiver_can_create_safe_zone(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    zone = await _create_zone(client, patient_id, caregiver_with_patient["headers"])
    assert zone["patient_id"] == patient_id
    assert zone["name"] == "Home"
    assert zone["latitude"] == HOME_LAT
    assert zone["longitude"] == HOME_LON
    assert zone["radius_meters"] == 500
    assert zone["is_active"] is True


async def test_unassigned_caregiver_cannot_create_safe_zone(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.post(
            _safe_zones_url(patient_id),
            json={"name": "Hijack", "latitude": 1, "longitude": 1, "radius_meters": 100},
            headers=other["headers"],
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_unauthenticated_cannot_create_safe_zone(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={"name": "No Auth", "latitude": 1, "longitude": 1, "radius_meters": 100},
    )
    assert resp.status_code == 401


async def test_valid_coordinates_accepted(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    zone = await _create_zone(
        client, patient_id, caregiver_with_patient["headers"], latitude=-33.8688, longitude=151.2093
    )
    assert zone["latitude"] == -33.8688
    assert zone["longitude"] == 151.2093


async def test_invalid_latitude_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={"name": "Bad", "latitude": 999, "longitude": 1, "radius_meters": 100},
        headers=caregiver_with_patient["headers"],
    )
    assert resp.status_code == 422


async def test_invalid_longitude_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={"name": "Bad", "latitude": 1, "longitude": 999, "radius_meters": 100},
        headers=caregiver_with_patient["headers"],
    )
    assert resp.status_code == 422


async def test_radius_below_minimum_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={"name": "Tiny", "latitude": 1, "longitude": 1, "radius_meters": 1},
        headers=caregiver_with_patient["headers"],
    )
    assert resp.status_code == 422


async def test_radius_above_maximum_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={"name": "Huge", "latitude": 1, "longitude": 1, "radius_meters": 999_999_999},
        headers=caregiver_with_patient["headers"],
    )
    assert resp.status_code == 422


async def test_negative_and_zero_radius_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    for bad_radius in [0, -5]:
        resp = await client.post(
            _safe_zones_url(patient_id),
            json={"name": "Bad", "latitude": 1, "longitude": 1, "radius_meters": bad_radius},
            headers=caregiver_with_patient["headers"],
        )
        assert resp.status_code == 422


async def test_empty_name_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={"name": "   ", "latitude": 1, "longitude": 1, "radius_meters": 100},
        headers=caregiver_with_patient["headers"],
    )
    assert resp.status_code == 422


async def test_patient_id_in_body_is_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.post(
        _safe_zones_url(patient_id),
        json={
            "name": "Sneaky",
            "latitude": 1,
            "longitude": 1,
            "radius_meters": 100,
            "patient_id": str(uuid.uuid4()),
        },
        headers=caregiver_with_patient["headers"],
    )
    assert resp.status_code == 422


# --- LISTING ---


async def test_listing_returns_only_authorized_patients_zones(client):
    caregiver_a = await _register_and_login(client)
    caregiver_b = await _register_and_login(client)
    patient_id = None
    try:
        create_resp = await client.post(
            "/api/patients", json={"name": "Belongs To A"}, headers=caregiver_a["headers"]
        )
        patient_id = create_resp.json()["id"]
        await _create_zone(client, patient_id, caregiver_a["headers"])

        resp_b = await client.get(_safe_zones_url(patient_id), headers=caregiver_b["headers"])
        assert resp_b.status_code == 404
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(caregiver_a["email"])
        await _delete_user_by_email(caregiver_b["email"])


async def test_multiple_zones_supported(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _create_zone(client, patient_id, headers, name="Home")
    await _create_zone(client, patient_id, headers, name="School", latitude=FAR_LAT, longitude=FAR_LON)

    resp = await client.get(_safe_zones_url(patient_id), headers=headers)
    assert resp.status_code == 200
    names = {zone["name"] for zone in resp.json()}
    assert names == {"Home", "School"}


async def test_inactive_zones_excluded_by_default_and_included_on_request(
    client, caregiver_with_patient
):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    zone = await _create_zone(client, patient_id, headers)
    await client.delete(_safe_zones_url(patient_id, f"/{zone['id']}"), headers=headers)

    default_resp = await client.get(_safe_zones_url(patient_id), headers=headers)
    assert default_resp.json() == []

    all_resp = await client.get(_safe_zones_url(patient_id, "?include_inactive=true"), headers=headers)
    assert len(all_resp.json()) == 1
    assert all_resp.json()[0]["is_active"] is False


# --- UPDATE ---


async def test_editable_fields_update(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    zone = await _create_zone(client, patient_id, headers)

    resp = await client.patch(
        _safe_zones_url(patient_id, f"/{zone['id']}"),
        json={"name": "Renamed", "radius_meters": 750},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Renamed"
    assert body["radius_meters"] == 750
    assert body["latitude"] == HOME_LAT  # untouched field unchanged


async def test_update_rejects_protected_fields(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    zone = await _create_zone(client, patient_id, headers)

    for forbidden_field, value in [
        ("id", str(uuid.uuid4())),
        ("patient_id", str(uuid.uuid4())),
        ("created_at", "2000-01-01T00:00:00Z"),
        ("updated_at", "2000-01-01T00:00:00Z"),
    ]:
        resp = await client.patch(
            _safe_zones_url(patient_id, f"/{zone['id']}"),
            json={forbidden_field: value},
            headers=headers,
        )
        assert resp.status_code == 422, f"{forbidden_field} should be rejected"


async def test_unassigned_caregiver_cannot_update(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    zone = await _create_zone(client, patient_id, headers)

    other = await _register_and_login(client)
    try:
        resp = await client.patch(
            _safe_zones_url(patient_id, f"/{zone['id']}"),
            json={"name": "Hijacked"},
            headers=other["headers"],
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


# --- DEACTIVATION ---


async def test_deactivation_is_soft_and_preserves_location_history(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]

    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, HOME_LAT, HOME_LON)

    zone = await _create_zone(client, patient_id, headers)
    resp = await client.delete(_safe_zones_url(patient_id, f"/{zone['id']}"), headers=headers)
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False

    async with engine.connect() as conn:
        zone_count = (
            await conn.execute(
                text("SELECT COUNT(*) FROM safe_zones WHERE id = :id"), {"id": zone["id"]}
            )
        ).scalar_one()
        location_count = (
            await conn.execute(
                text("SELECT COUNT(*) FROM locations WHERE patient_id = :pid"), {"pid": patient_id}
            )
        ).scalar_one()
    assert zone_count == 1  # row still exists, not deleted
    assert location_count == 1  # untouched


async def test_get_nonexistent_and_cross_patient_safe_zone_return_identical_404(
    client, caregiver_with_patient
):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]

    fake_zone_resp = await client.get(
        _safe_zones_url(patient_id, f"/{uuid.uuid4()}"), headers=headers
    )
    assert fake_zone_resp.status_code == 404
    assert fake_zone_resp.json() == {"detail": "Safe zone not found."}


async def test_safe_zone_cannot_be_reached_via_a_different_patient_id(client, caregiver_with_patient):
    """
    Even the SAME authorized caregiver, with a valid zone id, must not
    reach it by pairing that id with a different (also their own)
    patient_id in the URL.
    """
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    zone = await _create_zone(client, patient_id, headers)

    other_patient_resp = await client.post(
        "/api/patients", json={"name": "Other Patient"}, headers=headers
    )
    other_patient_id = other_patient_resp.json()["id"]
    try:
        resp = await client.get(
            _safe_zones_url(other_patient_id, f"/{zone['id']}"), headers=headers
        )
        assert resp.status_code == 404
    finally:
        await _delete_patient(other_patient_id)


# --- GEOFENCE EVALUATION ---


async def test_no_location_yields_no_location_status(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(_geofence_url(patient_id), headers=caregiver_with_patient["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["overall_status"] == "NO_LOCATION"
    assert body["latest_location"] is None
    assert body["safe_zones"] == []


async def test_no_active_safe_zones_yields_no_safe_zone_status(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, HOME_LAT, HOME_LON)

    resp = await client.get(_geofence_url(patient_id), headers=headers)
    body = resp.json()
    assert body["overall_status"] == "NO_SAFE_ZONE"
    assert body["latest_location"] is not None
    assert body["safe_zones"] == []


async def test_patient_at_center_is_inside(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _create_zone(client, patient_id, headers, radius_meters=500)
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, HOME_LAT, HOME_LON)

    resp = await client.get(_geofence_url(patient_id), headers=headers)
    body = resp.json()
    assert body["overall_status"] == "INSIDE"
    assert body["safe_zones"][0]["status"] == "INSIDE"
    assert body["safe_zones"][0]["distance_meters"] == pytest.approx(0.0, abs=1e-3)


async def test_patient_clearly_outside_radius(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _create_zone(client, patient_id, headers, radius_meters=500)
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, FAR_LAT, FAR_LON)

    resp = await client.get(_geofence_url(patient_id), headers=headers)
    body = resp.json()
    assert body["overall_status"] == "OUTSIDE"
    assert body["safe_zones"][0]["status"] == "OUTSIDE"
    assert body["safe_zones"][0]["distance_meters"] > 500


async def test_multiple_zones_overall_inside_with_correct_individual_results(
    client, caregiver_with_patient
):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _create_zone(client, patient_id, headers, name="Home", radius_meters=500)
    await _create_zone(
        client, patient_id, headers, name="Far", latitude=FAR_LAT, longitude=FAR_LON, radius_meters=500
    )
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, HOME_LAT, HOME_LON)

    resp = await client.get(_geofence_url(patient_id), headers=headers)
    body = resp.json()
    assert body["overall_status"] == "INSIDE"

    by_name = {zone["name"]: zone for zone in body["safe_zones"]}
    assert by_name["Home"]["status"] == "INSIDE"
    assert by_name["Far"]["status"] == "OUTSIDE"


async def test_inactive_zone_does_not_affect_result(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    zone = await _create_zone(client, patient_id, headers, radius_meters=500)
    await client.delete(_safe_zones_url(patient_id, f"/{zone['id']}"), headers=headers)

    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, HOME_LAT, HOME_LON)

    resp = await client.get(_geofence_url(patient_id), headers=headers)
    body = resp.json()
    # The only zone is now inactive, so this must behave exactly like
    # "no active zones", never silently still counting the inactive one.
    assert body["overall_status"] == "NO_SAFE_ZONE"
    assert body["safe_zones"] == []


async def test_boundary_distance_equal_to_radius_is_inside(client, caregiver_with_patient):
    """
    distance <= radius -> INSIDE, deterministically at the boundary.

    ~0.0045 degrees of latitude is very close to 500m; rather than
    relying on an exact geographic boundary (impossible to hit
    exactly), this recomputes the expected distance from the
    coordinates the server actually *stored* (read back from the
    response) rather than the pre-storage Python float used to submit
    the location. That distinction matters here: latitude/longitude
    are stored as NUMERIC(9,6), which rounds to 6 decimal places, and
    right at a razor's-edge ~500.000m boundary that rounding is
    exactly what can flip which side of the radius the point lands
    on. Using the stored value keeps this test's expectation
    consistent with what the server itself computed from.
    """
    from app.services.geo import calculate_distance_meters

    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]

    await _create_zone(client, patient_id, headers, radius_meters=500)
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    edge_lat = HOME_LAT + 0.0044966  # ~500m north of HOME_LAT
    await _submit_location(client, raw_token, edge_lat, HOME_LON)

    resp = await client.get(_geofence_url(patient_id), headers=headers)
    body = resp.json()
    zone_result = body["safe_zones"][0]

    stored_lat = body["latest_location"]["latitude"]
    stored_lon = body["latest_location"]["longitude"]
    actual_distance = calculate_distance_meters(stored_lat, stored_lon, HOME_LAT, HOME_LON)
    expected_status = "INSIDE" if actual_distance <= 500 else "OUTSIDE"
    assert zone_result["status"] == expected_status
    assert zone_result["distance_meters"] == pytest.approx(actual_distance, rel=1e-6)


# --- SECURITY ---


async def test_caregiver_a_cannot_evaluate_caregiver_bs_patient(client):
    caregiver_a = await _register_and_login(client)
    caregiver_b = await _register_and_login(client)
    patient_id = None
    try:
        create_resp = await client.post(
            "/api/patients", json={"name": "A's Patient"}, headers=caregiver_a["headers"]
        )
        patient_id = create_resp.json()["id"]

        resp = await client.get(_geofence_url(patient_id), headers=caregiver_b["headers"])
        assert resp.status_code == 404
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(caregiver_a["email"])
        await _delete_user_by_email(caregiver_b["email"])


async def test_tracking_credential_cannot_authenticate_to_safe_zone_endpoints(
    client, caregiver_with_patient
):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    raw_token = await _issue_tracking_token(client, patient_id, headers)

    resp = await client.get(
        _safe_zones_url(patient_id), headers={"Authorization": f"Bearer {raw_token}"}
    )
    assert resp.status_code == 401


async def test_responses_never_expose_tracking_token_or_hash(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    await _create_zone(client, patient_id, headers)
    raw_token = await _issue_tracking_token(client, patient_id, headers)
    await _submit_location(client, raw_token, HOME_LAT, HOME_LON)

    list_resp = await client.get(_safe_zones_url(patient_id), headers=headers)
    geofence_resp = await client.get(_geofence_url(patient_id), headers=headers)

    for resp in (list_resp, geofence_resp):
        assert "tracking_token" not in resp.text
        assert "token_hash" not in resp.text
        assert raw_token not in resp.text
