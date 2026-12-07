"""
End-to-end tests for the patient management API: create, list, get,
update, and status-change endpoints, plus the authorization rules
that scope every patient to its assigned caregiver(s).

Each test creates its own uniquely-emailed caregiver(s) and any
patients through the real HTTP API, and cleans everything up in a
fixture teardown or try/finally — the app's own request-scoped
sessions commit within each request, so (like test_auth.py) a
rollback after the fact isn't possible; cleanup is explicit DELETEs
instead.
"""

import uuid

import pytest
import pytest_asyncio
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.main import app

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)

TEST_PASSWORD = "correct-horse-battery"


def _unique_email(prefix: str = "patient-test") -> str:
    return f"{prefix}-{uuid.uuid4()}@example.com"


async def _delete_user_by_email(email: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM users WHERE email = :email"), {"email": email})


async def _delete_patient(patient_id: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM safe_zones WHERE patient_id = :pid"), {"pid": patient_id}
        )
        await conn.execute(
            text("DELETE FROM emergency_contacts WHERE patient_id = :pid"), {"pid": patient_id}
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
        json={"name": "Patient Test Caregiver", "email": email, "password": TEST_PASSWORD},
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
        "/api/patients", json={"name": "Fixture Patient"}, headers=caregiver["headers"]
    )
    assert resp.status_code == 201
    patient = resp.json()
    try:
        yield {**caregiver, "patient": patient}
    finally:
        await _delete_patient(patient["id"])


# --- CREATE ---


async def test_authenticated_caregiver_can_create_patient(client, caregiver):
    resp = await client.post(
        "/api/patients", json={"name": "New Patient"}, headers=caregiver["headers"]
    )
    try:
        assert resp.status_code == 201
        body = resp.json()
        assert body["name"] == "New Patient"
        assert body["status"] == "ACTIVE"
        assert "id" in body
    finally:
        if resp.status_code == 201:
            await _delete_patient(resp.json()["id"])


async def test_create_patient_requires_authentication(client):
    resp = await client.post("/api/patients", json={"name": "No Auth Patient"})
    assert resp.status_code == 401


async def test_creator_automatically_receives_patient_assignment(client, caregiver):
    resp = await client.post(
        "/api/patients", json={"name": "Assignment Check Patient"}, headers=caregiver["headers"]
    )
    patient_id = resp.json()["id"]
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT COUNT(*) FROM patient_caregivers "
                    "WHERE user_id = :uid AND patient_id = :pid AND is_active = true"
                ),
                {"uid": caregiver["user_id"], "pid": patient_id},
            )
            count = result.scalar_one()
        assert count == 1  # exactly one — never zero, never duplicated
    finally:
        await _delete_patient(patient_id)


async def test_create_patient_rejects_client_supplied_status(client, caregiver):
    resp = await client.post(
        "/api/patients",
        json={"name": "Sneaky Patient", "status": "ARCHIVED"},
        headers=caregiver["headers"],
    )
    assert resp.status_code == 422


async def test_create_patient_rejects_arbitrary_ownership_fields(client, caregiver):
    resp = await client.post(
        "/api/patients",
        json={"name": "Ownership Test", "user_id": str(uuid.uuid4())},
        headers=caregiver["headers"],
    )
    assert resp.status_code == 422


# --- LIST ---


async def test_caregiver_sees_only_assigned_patients(client):
    caregiver_a = await _register_and_login(client)
    caregiver_b = await _register_and_login(client)
    patient_id = None
    try:
        create_resp = await client.post(
            "/api/patients", json={"name": "Belongs To A"}, headers=caregiver_a["headers"]
        )
        patient_id = create_resp.json()["id"]

        list_a = await client.get("/api/patients", headers=caregiver_a["headers"])
        list_b = await client.get("/api/patients", headers=caregiver_b["headers"])

        assert any(p["id"] == patient_id for p in list_a.json())
        assert all(p["id"] != patient_id for p in list_b.json())
        assert list_b.json() == []
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(caregiver_a["email"])
        await _delete_user_by_email(caregiver_b["email"])


async def test_list_patients_requires_authentication(client):
    resp = await client.get("/api/patients")
    assert resp.status_code == 401


async def test_list_defaults_to_active_and_supports_status_filter(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]

    active_list = await client.get("/api/patients", headers=headers)
    assert any(p["id"] == patient_id for p in active_list.json())

    await client.patch(
        f"/api/patients/{patient_id}/status", json={"status": "ARCHIVED"}, headers=headers
    )

    active_list_after = await client.get("/api/patients", headers=headers)
    assert all(p["id"] != patient_id for p in active_list_after.json())

    archived_list = await client.get("/api/patients?status=ARCHIVED", headers=headers)
    assert any(p["id"] == patient_id for p in archived_list.json())


# --- GET ---


async def test_assigned_caregiver_can_retrieve_patient(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(
        f"/api/patients/{patient_id}", headers=caregiver_with_patient["headers"]
    )
    assert resp.status_code == 200
    assert resp.json()["id"] == patient_id


async def test_unassigned_caregiver_cannot_retrieve_patient(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.get(f"/api/patients/{patient_id}", headers=other["headers"])
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_nonexistent_patient_handled_safely(client, caregiver):
    fake_id = str(uuid.uuid4())
    resp = await client.get(f"/api/patients/{fake_id}", headers=caregiver["headers"])
    assert resp.status_code == 404


async def test_get_patient_requires_authentication(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    resp = await client.get(f"/api/patients/{patient_id}")
    assert resp.status_code == 401


async def test_unauthorized_and_nonexistent_patient_return_identical_response(
    client, caregiver_with_patient
):
    """Enumeration protection: an unauthorized caregiver cannot
    distinguish "exists but not mine" from "doesn't exist"."""
    real_patient_id = caregiver_with_patient["patient"]["id"]
    fake_id = str(uuid.uuid4())
    other = await _register_and_login(client)
    try:
        real_resp = await client.get(f"/api/patients/{real_patient_id}", headers=other["headers"])
        fake_resp = await client.get(f"/api/patients/{fake_id}", headers=other["headers"])
        assert real_resp.status_code == fake_resp.status_code == 404
        assert real_resp.json() == fake_resp.json()
    finally:
        await _delete_user_by_email(other["email"])


# --- UPDATE ---


async def test_assigned_caregiver_can_update_patient(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp = await client.patch(
        f"/api/patients/{patient_id}", json={"phone": "1112223333"}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json()["phone"] == "1112223333"


async def test_unassigned_caregiver_cannot_update_patient(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.patch(
            f"/api/patients/{patient_id}", json={"name": "Hijacked"}, headers=other["headers"]
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_update_rejects_protected_fields(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    for forbidden_field, value in [
        ("id", str(uuid.uuid4())),
        ("status", "ARCHIVED"),
        ("created_at", "2000-01-01T00:00:00Z"),
        ("updated_at", "2000-01-01T00:00:00Z"),
    ]:
        resp = await client.patch(
            f"/api/patients/{patient_id}", json={forbidden_field: value}, headers=headers
        )
        assert resp.status_code == 422, f"{forbidden_field} should be rejected"


async def test_update_changes_updated_at(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    original_updated_at = caregiver_with_patient["patient"]["updated_at"]

    resp = await client.patch(
        f"/api/patients/{patient_id}", json={"address": "123 New Address"}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json()["updated_at"] != original_updated_at


# --- STATUS ---


async def test_assigned_caregiver_can_change_status(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp = await client.patch(
        f"/api/patients/{patient_id}/status", json={"status": "INACTIVE"}, headers=headers
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "INACTIVE"


async def test_invalid_status_rejected(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]
    resp = await client.patch(
        f"/api/patients/{patient_id}/status", json={"status": "DELETED"}, headers=headers
    )
    assert resp.status_code == 422


async def test_unassigned_caregiver_cannot_change_status(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    other = await _register_and_login(client)
    try:
        resp = await client.patch(
            f"/api/patients/{patient_id}/status",
            json={"status": "ARCHIVED"},
            headers=other["headers"],
        )
        assert resp.status_code == 404
    finally:
        await _delete_user_by_email(other["email"])


async def test_archiving_is_a_soft_operation(client, caregiver_with_patient):
    patient_id = caregiver_with_patient["patient"]["id"]
    headers = caregiver_with_patient["headers"]

    resp = await client.patch(
        f"/api/patients/{patient_id}/status", json={"status": "ARCHIVED"}, headers=headers
    )
    assert resp.status_code == 200

    # The row must still exist in the database — archiving never deletes it.
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT status FROM patients WHERE id = :pid"), {"pid": patient_id}
        )
        row_status = result.scalar_one()
    assert row_status == "ARCHIVED"

    # And it must still be directly retrievable by id.
    get_resp = await client.get(f"/api/patients/{patient_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["status"] == "ARCHIVED"


# --- SECURITY ---


async def test_changing_patient_id_cannot_bypass_authorization(client, caregiver_with_patient):
    """A malicious caregiver cannot access another patient by simply
    editing the patient_id in the URL, even with their own valid token."""
    real_patient_id = caregiver_with_patient["patient"]["id"]
    attacker = await _register_and_login(client)
    attacker_patient_id = None
    try:
        create_resp = await client.post(
            "/api/patients", json={"name": "Attacker Own Patient"}, headers=attacker["headers"]
        )
        attacker_patient_id = create_resp.json()["id"]

        resp = await client.get(
            f"/api/patients/{real_patient_id}", headers=attacker["headers"]
        )
        assert resp.status_code == 404
    finally:
        if attacker_patient_id:
            await _delete_patient(attacker_patient_id)
        await _delete_user_by_email(attacker["email"])


async def test_patient_response_has_no_authentication_fields(client, caregiver_with_patient):
    patient = caregiver_with_patient["patient"]
    assert "password" not in patient
    assert "password_hash" not in patient
    assert "role" not in patient
    assert "email" not in patient


# --- TRANSACTIONS ---


async def test_failed_creator_assignment_rolls_back_patient_creation():
    """
    Directly exercises the create_patient service function with a
    creator_user_id that does not exist in `users` — this makes the
    caregiver-assignment insert violate its foreign key, and the
    whole transaction (including the patient row) must roll back: no
    orphan patient should be left behind.
    """
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    from app.schemas.patient import PatientCreate
    from app.services import patient_service

    fake_creator_id = uuid.uuid4()  # never persisted to `users`
    marker_name = f"Should Not Persist {uuid.uuid4()}"

    async with AsyncSessionLocal() as session:
        with pytest.raises(HTTPException):
            await patient_service.create_patient(
                session, fake_creator_id, PatientCreate(name=marker_name)
            )
        await session.rollback()

    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT COUNT(*) FROM patients WHERE name = :name"), {"name": marker_name}
        )
        count = result.scalar_one()
    assert count == 0


# --- WITH-ACCOUNT REGRESSION TESTS (F1) ---


async def test_create_patient_with_account_success(client):
    caregiver = await _register_and_login(client)
    patient_email = _unique_email("pat-acc")
    patient_id = None
    try:
        payload = {
            "name": "Full Account Patient",
            "patient_email": patient_email,
            "password": "StrongPassword123!",
            "stay_area_name": "Home Base",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "radius_meters": 450.0,
            "emergency_contact_name": "Emergency Person",
            "emergency_contact_phone": "+91 9988776655",
        }
        resp = await client.post(
            "/api/patients/with-account",
            json=payload,
            headers=caregiver["headers"],
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["email"] == patient_email.lower()
        assert body["portal_url"] == "/patient/login"
        assert body["patient"]["name"] == "Full Account Patient"
        patient_id = body["patient"]["id"]

        # Confirm patient is accessible in GET /api/patients
        get_resp = await client.get(f"/api/patients/{patient_id}", headers=caregiver["headers"])
        assert get_resp.status_code == 200

        # Confirm safe zone was created
        sz_resp = await client.get(f"/api/patients/{patient_id}/safe-zones", headers=caregiver["headers"])
        assert sz_resp.status_code == 200
        assert len(sz_resp.json()) >= 1
        assert sz_resp.json()[0]["name"] == "Home Base"
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(patient_email)
        await _delete_user_by_email(caregiver["email"])


async def test_create_patient_with_account_duplicate_email(client):
    caregiver = await _register_and_login(client)
    patient_email = _unique_email("pat-dup")
    patient_id = None
    try:
        payload = {
            "name": "First Patient",
            "patient_email": patient_email,
            "password": "StrongPassword123!",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "radius_meters": 300.0,
        }
        first = await client.post("/api/patients/with-account", json=payload, headers=caregiver["headers"])
        assert first.status_code == 201
        patient_id = first.json()["patient"]["id"]

        # Attempt duplicate email (case-insensitive)
        payload["patient_email"] = patient_email.upper()
        payload["name"] = "Second Patient"
        dup = await client.post("/api/patients/with-account", json=payload, headers=caregiver["headers"])
        assert dup.status_code == 409
        assert "already exists" in dup.json()["detail"].lower()
    finally:
        if patient_id:
            await _delete_patient(patient_id)
        await _delete_user_by_email(patient_email)
        await _delete_user_by_email(caregiver["email"])


async def test_create_patient_with_account_weak_password(client):
    caregiver = await _register_and_login(client)
    try:
        payload = {
            "name": "Weak Pass Patient",
            "patient_email": _unique_email("pat-weak"),
            "password": "short", # < 8 chars
            "latitude": 12.9716,
            "longitude": 77.5946,
            "radius_meters": 300.0,
        }
        resp = await client.post("/api/patients/with-account", json=payload, headers=caregiver["headers"])
        assert resp.status_code == 422
    finally:
        await _delete_user_by_email(caregiver["email"])


async def test_create_patient_with_account_unauthorized(client):
    payload = {
        "name": "Unauth Patient",
        "patient_email": _unique_email("pat-unauth"),
        "password": "StrongPassword123!",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "radius_meters": 300.0,
    }
    resp = await client.post("/api/patients/with-account", json=payload)
    assert resp.status_code == 401


async def test_create_patient_with_account_rejects_other_methods(client):
    caregiver = await _register_and_login(client)
    try:
        # PUT on /with-account is 405 Method Not Allowed
        resp_put = await client.put("/api/patients/with-account", json={}, headers=caregiver["headers"])
        assert resp_put.status_code == 405
    finally:
        await _delete_user_by_email(caregiver["email"])

