"""
Tests for T2: DELETE /api/patients/{id} and Archive/Restore lifecycle.

Covers:
- Unauthenticated -> 401
- Unassigned caregiver -> 404 (identical to nonexistent)
- Nonexistent patient -> 404
- Multi-caregiver unlinking (caller unlinked, other caregiver keeps access)
- Last caregiver permanent deletion with full cascade
- Archive and restore status transitions
"""

import uuid
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.main import app
from app.models.alert import Alert
from app.models.location import Location
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.safe_zone import SafeZone
from app.models.user import User


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


async def _register_caregiver(client: AsyncClient, name: str = "Test Caregiver") -> dict:
    email = f"caregiver-{uuid.uuid4()}@example.com"
    await client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "Password123!"},
    )
    res = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    token = res.json()["access_token"]
    user_id = res.json().get("user", {}).get("id")
    return {"email": email, "token": token, "user_id": user_id, "headers": {"Authorization": f"Bearer {token}"}}


async def _create_patient(client: AsyncClient, caregiver: dict, name: str = "Deletable Patient") -> dict:
    p_email = f"patient-{uuid.uuid4()}@example.com"
    res = await client.post(
        "/api/patients/with-account",
        json={
            "name": name,
            "patient_email": p_email,
            "password": "Password123!",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "radius_meters": 300.0,
        },
        headers=caregiver["headers"],
    )
    assert res.status_code == 201, res.text
    return res.json()


async def test_delete_unauthenticated_rejected(client):
    random_id = uuid.uuid4()
    resp = await client.delete(f"/api/patients/{random_id}")
    assert resp.status_code == 401


async def test_delete_unassigned_caregiver_returns_404(client):
    c1 = await _register_caregiver(client, "Caregiver 1")
    c2 = await _register_caregiver(client, "Caregiver 2")
    created = await _create_patient(client, c1, "Patient Owned By C1")
    pid = created["patient"]["id"]

    resp = await client.delete(f"/api/patients/{pid}", headers=c2["headers"])
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Patient not found."


async def test_delete_nonexistent_returns_identical_404(client):
    c1 = await _register_caregiver(client, "Caregiver 1")
    fake_id = uuid.uuid4()
    resp = await client.delete(f"/api/patients/{fake_id}", headers=c1["headers"])
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Patient not found."


async def test_delete_with_multiple_caregivers_unlinks_caller_only(client):
    c1 = await _register_caregiver(client, "Caregiver 1")
    c2 = await _register_caregiver(client, "Caregiver 2")
    created = await _create_patient(client, c1, "Shared Patient")
    pid = created["patient"]["id"]

    # Link c2 to this patient directly in DB
    async with AsyncSessionLocal() as db:
        # Get c2 user
        u2 = (await db.execute(select(User).where(User.email == c2["email"]))).scalar_one()
        link2 = PatientCaregiver(user_id=u2.id, patient_id=uuid.UUID(pid), is_active=True)
        db.add(link2)
        await db.commit()

    # C1 calls delete
    del_resp = await client.delete(f"/api/patients/{pid}", headers=c1["headers"])
    assert del_resp.status_code == 200
    data = del_resp.json()
    assert data["action"] == "unlinked"
    assert "removed from your list" in data["message"].lower()

    # C1 can no longer access patient (404)
    get_c1 = await client.get(f"/api/patients/{pid}", headers=c1["headers"])
    assert get_c1.status_code == 404

    # C2 STILL CAN access patient (200)
    get_c2 = await client.get(f"/api/patients/{pid}", headers=c2["headers"])
    assert get_c2.status_code == 200
    assert get_c2.json()["name"] == "Shared Patient"


async def test_delete_last_caregiver_permanently_cascades_everything(client):
    caregiver = await _register_caregiver(client, "Sole Caregiver")
    created = await _create_patient(client, caregiver, "Cascade Patient")
    pid = created["patient"]["id"]
    patient_user_email = created["email"]

    # Add a location and safe zone to verify cascade
    token_resp = await client.post(f"/api/patients/{pid}/tracking", headers=caregiver["headers"])
    t_token = token_resp.json()["tracking_token"]

    await client.post(
        "/api/tracking/location",
        json={
            "tracking_token": t_token,
            "latitude": 37.7750,
            "longitude": -122.4190,
            "timestamp": "2026-11-20T12:00:00Z",
        },
    )

    # Perform DELETE as sole caregiver
    del_resp = await client.delete(f"/api/patients/{pid}", headers=caregiver["headers"])
    assert del_resp.status_code == 200
    data = del_resp.json()
    assert data["action"] == "deleted"
    assert "permanently deleted" in data["message"].lower()

    # Verify patient is gone
    get_resp = await client.get(f"/api/patients/{pid}", headers=caregiver["headers"])
    assert get_resp.status_code == 404

    # Direct DB inspection to verify full cascade across dependent tables
    async with AsyncSessionLocal() as db:
        pat = await db.get(Patient, uuid.UUID(pid))
        assert pat is None

        locs = (await db.execute(select(Location).where(Location.patient_id == uuid.UUID(pid)))).scalars().all()
        assert len(locs) == 0

        zones = (await db.execute(select(SafeZone).where(SafeZone.patient_id == uuid.UUID(pid)))).scalars().all()
        assert len(zones) == 0

        links = (await db.execute(select(PatientCaregiver).where(PatientCaregiver.patient_id == uuid.UUID(pid)))).scalars().all()
        assert len(links) == 0

        # Patient login user must also be deleted
        patient_user = (await db.execute(select(User).where(User.email == patient_user_email))).scalar_one_or_none()
        assert patient_user is None


async def test_archive_and_restore_patient_status(client):
    caregiver = await _register_caregiver(client, "Archive Caregiver")
    created = await _create_patient(client, caregiver, "Archivable Patient")
    pid = created["patient"]["id"]

    # 1. Archive patient
    arch_resp = await client.patch(
        f"/api/patients/{pid}/status",
        json={"status": "ARCHIVED"},
        headers=caregiver["headers"],
    )
    assert arch_resp.status_code == 200
    assert arch_resp.json()["status"] == "ARCHIVED"

    # 2. List default (active) should not include archived patient
    list_active = await client.get("/api/patients", headers=caregiver["headers"])
    assert not any(p["id"] == pid for p in list_active.json())

    # 3. List with status=ARCHIVED includes patient
    list_archived = await client.get("/api/patients?status=ARCHIVED", headers=caregiver["headers"])
    assert any(p["id"] == pid for p in list_archived.json())

    # 4. Restore patient
    restore_resp = await client.patch(
        f"/api/patients/{pid}/status",
        json={"status": "ACTIVE"},
        headers=caregiver["headers"],
    )
    assert restore_resp.status_code == 200
    assert restore_resp.json()["status"] == "ACTIVE"

    # 5. List default again includes restored patient
    list_active_again = await client.get("/api/patients", headers=caregiver["headers"])
    assert any(p["id"] == pid for p in list_active_again.json())


async def test_create_patient_with_account_trims_name_and_allows_patient_login(client):
    caregiver = await _register_caregiver(client, "Trim Caregiver")
    p_email = f"patient-{uuid.uuid4()}@example.com"
    res = await client.post(
        "/api/patients/with-account",
        json={
            "name": "  Likith  ",
            "patient_email": f"  {p_email.upper()}  ",
            "password": "Password123!",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "radius_meters": 300.0,
        },
        headers=caregiver["headers"],
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["patient"]["name"] == "Likith"

    login_res = await client.post(
        "/api/auth/patient/login",
        json={"email": p_email, "password": "Password123!"},
    )
    assert login_res.status_code == 200, login_res.text
    assert login_res.json()["access_token"]

    # Clean up
    pid = body["patient"]["id"]
    del_res = await client.delete(f"/api/patients/{pid}", headers=caregiver["headers"])
    assert del_res.status_code == 200


async def test_delete_patient_with_b7_records_succeeds(client):
    caregiver = await _register_caregiver(client, "B7 Delete Caregiver")
    created = await _create_patient(client, caregiver, "B7 Cascade Patient")
    pid = created["patient"]["id"]

    # Create B7 records: check-in, appointment, share link, id card, location ping
    assert (await client.post(f"/api/patients/{pid}/check-ins", json={"prompt_message": "OK?", "expires_in_minutes": 30}, headers=caregiver["headers"])).status_code == 201
    assert (await client.post(f"/api/patients/{pid}/appointments", json={"title": "Doc", "scheduled_at": "2026-12-01T10:00:00Z", "remind_minutes_before": 30}, headers=caregiver["headers"])).status_code == 201
    assert (await client.post(f"/api/patients/{pid}/share-links", json={"label": "Family", "expires_in_minutes": 60}, headers=caregiver["headers"])).status_code == 201
    assert (await client.put(f"/api/patients/{pid}/id-card", json={"public_display_name": "B7 P", "ice_contact_name": "Caregiver", "ice_contact_phone": "+15550001111"}, headers=caregiver["headers"])).status_code == 200
    assert (await client.post(f"/api/patients/{pid}/location-ping", headers=caregiver["headers"])).status_code == 201

    del_resp = await client.delete(f"/api/patients/{pid}", headers=caregiver["headers"])
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json()["action"] == "deleted"
