"""
Integration tests for mobile additions:
- App configuration (/api/app/config)
- Device push token registration & unregistration (/api/devices/register, /api/devices/{token})
- Batch location upload with client_id deduplication (/api/patient-portal/location/batch)
- Medication upcoming schedule (/api/patient-portal/medications/schedule)
- Idempotent dose taking with client taken_at
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.main import app
from app.models.device_token import DeviceToken
from app.models.location import Location
from app.models.medication import Medication, MedicationDose, MedicationSchedule, DoseStatus
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.services.security import create_access_token, hash_password


@pytest_asyncio.fixture
async def async_client():
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


@pytest.mark.asyncio
async def test_app_config_endpoint(async_client: AsyncClient):
    resp = await async_client.get("/api/app/config")
    assert resp.status_code == 200
    data = resp.json()
    assert data["app_name"] == settings.app_name
    assert "version" in data
    assert "min_mobile_version" in data
    assert "capabilities" in data
    assert data["capabilities"]["offline_queue"] is True
    assert data["capabilities"]["medications"] is True


@pytest.mark.asyncio
async def test_device_tokens_registration_and_unregistration(async_client: AsyncClient):
    user_email = f"devicetest_{uuid.uuid4().hex[:8]}@example.com"
    async with AsyncSessionLocal() as db:
        user = User(
            name="Device Test User",
            email=user_email,
            password_hash=hash_password("ValidPassword123!"),
            role=UserRole.CAREGIVER,
            is_active=True,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        user_id = user.id

    token = create_access_token(str(user_id), role=UserRole.CAREGIVER.value)
    headers = {"Authorization": f"Bearer {token}"}

    try:
        # Unauthenticated should fail
        fail_resp = await async_client.post(
            "/api/devices/register", json={"token": "test-device-token-123", "platform": "android"}
        )
        assert fail_resp.status_code == 401

        # Authenticated registration
        device_token_str = f"fcm-token-{uuid.uuid4().hex}"
        reg_resp = await async_client.post(
            "/api/devices/register",
            headers=headers,
            json={"token": device_token_str, "platform": "android"},
        )
        assert reg_resp.status_code == 200
        assert reg_resp.json()["status"] == "registered"

        # Verify stored in DB
        async with AsyncSessionLocal() as db:
            stmt = select(DeviceToken).where(DeviceToken.token == device_token_str)
            res = await db.execute(stmt)
            dev_token_row = res.scalar_one_or_none()
            assert dev_token_row is not None
            assert dev_token_row.user_id == user_id
            assert dev_token_row.is_active is True

        # Re-registering same token is idempotent
        re_resp = await async_client.post(
            "/api/devices/register",
            headers=headers,
            json={"token": device_token_str, "platform": "android"},
        )
        assert re_resp.status_code == 200

        # Unregister token
        unreg_resp = await async_client.delete(f"/api/devices/{device_token_str}", headers=headers)
        assert unreg_resp.status_code == 200
        assert unreg_resp.json()["status"] == "unregistered"

        async with AsyncSessionLocal() as db:
            stmt = select(DeviceToken).where(DeviceToken.token == device_token_str)
            res = await db.execute(stmt)
            dev_token_row = res.scalar_one_or_none()
            assert dev_token_row.is_active is False
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})


@pytest.mark.asyncio
async def test_patient_batch_location_upload_and_idempotency(async_client: AsyncClient):
    user_email = f"batch_{uuid.uuid4().hex[:8]}@example.com"
    async with AsyncSessionLocal() as db:
        user = User(
            name="Batch Patient",
            email=user_email,
            password_hash=hash_password("ValidPassword123!"),
            role=UserRole.PATIENT,
            is_active=True,
        )
        db.add(user)
        await db.flush()

        patient = Patient(
            user_id=user.id,
            name="Batch Patient",
            status="ACTIVE",
        )
        db.add(patient)
        await db.commit()
        await db.refresh(user)
        await db.refresh(patient)
        user_id = user.id
        patient_id = patient.id

    patient_token = create_access_token(str(user_id), role=UserRole.PATIENT.value)
    headers = {"Authorization": f"Bearer {patient_token}"}

    now = datetime.now(timezone.utc)
    p1_client_id = f"client-loc-{uuid.uuid4().hex}"
    p2_client_id = f"client-loc-{uuid.uuid4().hex}"

    batch_payload = {
        "points": [
            {
                "client_id": p1_client_id,
                "latitude": 12.9716,
                "longitude": 77.5946,
                "accuracy": 15.0,
                "timestamp": (now - timedelta(minutes=5)).isoformat(),
                "battery_level": 0.85,
                "is_charging": False,
                "is_heartbeat": False,
            },
            {
                "client_id": p2_client_id,
                "latitude": 12.9720,
                "longitude": 77.5950,
                "accuracy": 12.0,
                "timestamp": (now - timedelta(minutes=2)).isoformat(),
                "battery_level": 0.84,
                "is_charging": False,
                "is_heartbeat": False,
            },
        ]
    }

    try:
        # Submit batch
        resp = await async_client.post(
            "/api/patient-portal/location/batch",
            headers=headers,
            json=batch_payload,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["status"] == "success"
        assert data["processed_count"] == 2
        assert data["ignored_count"] == 0

        # Re-submit same batch: should deduplicate idempotently
        resp_re = await async_client.post(
            "/api/patient-portal/location/batch",
            headers=headers,
            json=batch_payload,
        )
        assert resp_re.status_code == 201
        data_re = resp_re.json()
        assert data_re["processed_count"] == 0
        assert data_re["ignored_count"] == 2
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM locations WHERE patient_id = :pid"), {"pid": patient_id})
            await conn.execute(text("DELETE FROM patients WHERE id = :pid"), {"pid": patient_id})
            await conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})


@pytest.mark.asyncio
async def test_patient_medication_schedule_endpoint(async_client: AsyncClient):
    user_email = f"med_{uuid.uuid4().hex[:8]}@example.com"
    async with AsyncSessionLocal() as db:
        user = User(
            name="Med Patient",
            email=user_email,
            password_hash=hash_password("ValidPassword123!"),
            role=UserRole.PATIENT,
            is_active=True,
        )
        db.add(user)
        await db.flush()

        patient = Patient(
            user_id=user.id,
            name="Med Patient",
            status="ACTIVE",
        )
        db.add(patient)
        await db.flush()

        # Create medication and schedule
        med = Medication(
            patient_id=patient.id,
            name="Donepezil",
            dosage_notes="10mg once daily",
            instructions="Take with water at bedtime",
            is_active=True,
        )
        db.add(med)
        await db.flush()

        sched = MedicationSchedule(
            medication_id=med.id,
            patient_id=patient.id,
            time_of_day="21:00",
            is_active=True,
        )
        db.add(sched)
        await db.commit()
        await db.refresh(user)
        await db.refresh(patient)
        user_id = user.id
        patient_id = patient.id
        med_id = med.id

    patient_token = create_access_token(str(user_id), role=UserRole.PATIENT.value)
    headers = {"Authorization": f"Bearer {patient_token}"}

    try:
        # Query 7-day schedule
        resp = await async_client.get(
            "/api/patient-portal/medications/schedule?days=7",
            headers=headers,
        )
        assert resp.status_code == 200
        doses = resp.json()
        assert isinstance(doses, list)
        assert len(doses) >= 1
        first_dose = doses[0]
        assert first_dose["medication_name"] == "Donepezil"
        assert "scheduled_for" in first_dose
        assert "status" in first_dose
        assert "response_window_minutes" in first_dose
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM medication_doses WHERE patient_id = :pid"), {"pid": patient_id})
            await conn.execute(text("DELETE FROM medication_schedules WHERE medication_id = :mid"), {"mid": med_id})
            await conn.execute(text("DELETE FROM medications WHERE id = :mid"), {"mid": med_id})
            await conn.execute(text("DELETE FROM patients WHERE id = :pid"), {"pid": patient_id})
            await conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})


@pytest.mark.asyncio
async def test_take_dose_with_client_taken_at(async_client: AsyncClient):
    user_email = f"takedose_{uuid.uuid4().hex[:8]}@example.com"
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        user = User(
            name="Take Dose Patient",
            email=user_email,
            password_hash=hash_password("ValidPassword123!"),
            role=UserRole.PATIENT,
            is_active=True,
        )
        db.add(user)
        await db.flush()

        patient = Patient(
            user_id=user.id,
            name="Take Dose Patient",
            status="ACTIVE",
        )
        db.add(patient)
        await db.flush()

        med = Medication(
            patient_id=patient.id,
            name="Memantine",
            is_active=True,
        )
        db.add(med)
        await db.flush()

        sched = MedicationSchedule(
            medication_id=med.id,
            patient_id=patient.id,
            time_of_day="08:00",
            is_active=True,
        )
        db.add(sched)
        await db.flush()

        dose = MedicationDose(
            schedule_id=sched.id,
            patient_id=patient.id,
            due_at=now,
            status=DoseStatus.DUE.value,
        )
        db.add(dose)
        await db.commit()
        await db.refresh(user)
        await db.refresh(patient)
        user_id = user.id
        patient_id = patient.id
        med_id = med.id
        dose_id = dose.id

    patient_token = create_access_token(str(user_id), role=UserRole.PATIENT.value)
    headers = {"Authorization": f"Bearer {patient_token}"}

    try:
        # Patient takes dose with offline client timestamp
        client_taken_time = now - timedelta(minutes=3)
        resp = await async_client.post(
            f"/api/patient-portal/doses/{dose_id}/take",
            headers=headers,
            json={"taken_at": client_taken_time.isoformat()},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == DoseStatus.TAKEN.value

        # Calling take again on already-taken dose is idempotent
        resp_again = await async_client.post(
            f"/api/patient-portal/doses/{dose_id}/take",
            headers=headers,
            json={"taken_at": client_taken_time.isoformat()},
        )
        assert resp_again.status_code == 200
        assert resp_again.json()["status"] == DoseStatus.TAKEN.value
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM medication_doses WHERE patient_id = :pid"), {"pid": patient_id})
            await conn.execute(text("DELETE FROM medication_schedules WHERE medication_id = :mid"), {"mid": med_id})
            await conn.execute(text("DELETE FROM medications WHERE id = :mid"), {"mid": med_id})
            await conn.execute(text("DELETE FROM patients WHERE id = :pid"), {"pid": patient_id})
            await conn.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
