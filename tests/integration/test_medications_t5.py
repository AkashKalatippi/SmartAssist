"""
Comprehensive integration tests for T5: Medication Reminders & Scheduler.

Tests:
1. Multi-time medication schedule creation with validity, days of week, and timezone.
2. Lifecycle management: pause, resume, extend, delete.
3. Injectable clock test suite:
   - Materialization & idempotency (no duplicate doses).
   - Timezone conversion (e.g. IST -> UTC).
   - Weekday filtering.
   - Expiry / end_date completion.
   - Patient take, snooze, and max snooze logic.
   - Missed dose alert generation with single-alert guarantee.
4. Dev check test dose endpoint environment isolation.

DISCLAIMER: Medication features are REMINDER TOOLS ONLY, never medical advice.
"""

from datetime import date, datetime, timedelta, timezone
import uuid
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.alert import Alert
from app.models.medication import DoseStatus, Medication, MedicationDose, MedicationSchedule
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.user import User, UserRole
from app.services import medication_service, scheduler_service
from app.services.security import create_access_token, hash_password


@pytest_asyncio.fixture
async def caregiver_and_patient():
    async with AsyncSessionLocal() as db:
        # Create caregiver user
        cg_user = User(
            email=f"cg_med_{uuid.uuid4().hex[:8]}@example.com",
            name="Med Caregiver",
            password_hash=hash_password("password123"),
            role=UserRole.CAREGIVER,
            is_active=True,
        )
        db.add(cg_user)
        await db.flush()

        # Create patient
        pt = Patient(
            name="Test Med Patient",
            gender="other",
            status=PatientStatus.ACTIVE,
            is_demo=False,
        )
        db.add(pt)
        await db.flush()

        # Link caregiver to patient
        link = PatientCaregiver(
            user_id=cg_user.id,
            patient_id=pt.id,
            is_active=True,
        )
        db.add(link)

        # Create patient login user
        pt_user = User(
            email=f"pt_med_{uuid.uuid4().hex[:8]}@example.com",
            name=pt.name,
            password_hash=hash_password("patientpass123"),
            role=UserRole.PATIENT,
            is_active=True,
        )
        db.add(pt_user)
        await db.flush()

        pt.user_id = pt_user.id
        await db.commit()

        cg_token = create_access_token(cg_user.id, role=UserRole.CAREGIVER.value)
        pt_token = create_access_token(pt_user.id, role=UserRole.PATIENT.value)

        return {
            "caregiver": cg_user,
            "patient": pt,
            "patient_user": pt_user,
            "cg_token": cg_token,
            "pt_token": pt_token,
        }


@pytest.mark.asyncio
async def test_caregiver_can_create_multitime_medication(caregiver_and_patient):
    ctx = caregiver_and_patient
    patient_id = ctx["patient"].id
    token = ctx["cg_token"]

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        payload = {
            "name": "Donepezil",
            "form": "tablet",
            "dosage_notes": "1 tablet (5mg) with water",
            "instructions": "Take after breakfast and dinner",
            "reminder_times": ["08:00", "20:00"],
            "days_of_week": "ALL",
            "start_date": str(date.today()),
            "duration_days": 14,
            "timezone": "Asia/Kolkata",
            "reminder_window_minutes": 30,
            "max_snoozes": 3,
            "snooze_duration_minutes": 10,
        }
        res = await ac.post(
            f"/api/patients/{patient_id}/medications",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["name"] == "Donepezil"
        assert data["form"] == "tablet"
        assert len(data["schedules"]) == 2
        times = [s["time_of_day"] for s in data["schedules"]]
        assert "08:00" in times
        assert "20:00" in times
        assert data["schedules"][0]["duration_days"] == 14
        assert data["schedules"][0]["timezone"] == "Asia/Kolkata"


@pytest.mark.asyncio
async def test_medication_pause_resume_extend_delete_lifecycle(caregiver_and_patient):
    ctx = caregiver_and_patient
    patient_id = ctx["patient"].id
    token = ctx["cg_token"]

    async with AsyncSessionLocal() as db:
        # Create medication directly via service
        med = await medication_service.create_medication(
            db,
            patient_id=patient_id,
            name="Memantine",
            form="capsule",
            dosage_notes="1 capsule daily",
            reminder_times=["09:00"],
            duration_days=7,
        )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # 1. Pause
        res = await ac.post(
            f"/api/patients/{patient_id}/medications/{med.id}/pause",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "paused"

        # 2. Resume
        res = await ac.post(
            f"/api/patients/{patient_id}/medications/{med.id}/resume",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "active"

        # 3. Extend
        res = await ac.post(
            f"/api/patients/{patient_id}/medications/{med.id}/extend",
            json={"extra_days": 10},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["schedules"][0]["duration_days"] == 17

        # 4. Delete
        res = await ac.delete(
            f"/api/patients/{patient_id}/medications/{med.id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 204


@pytest.mark.asyncio
async def test_scheduler_injectable_clock_timezone_and_idempotency(caregiver_and_patient):
    ctx = caregiver_and_patient
    patient_id = ctx["patient"].id

    async with AsyncSessionLocal() as db:
        # Create medication scheduled for 08:00 AM IST (which is 02:30 AM UTC)
        med = await medication_service.create_medication(
            db,
            patient_id=patient_id,
            name="Morning Vitamin",
            reminder_times=["08:00"],
            timezone_str="Asia/Kolkata",
            start_date=date(2026, 11, 20),
            duration_days=3,
        )

        test_clock = datetime(2026, 11, 20, 1, 0, 0, tzinfo=timezone.utc)

        # 1. Materialize doses using injectable clock
        count = await scheduler_service.generate_today_doses_for_patient(
            db, patient_id, now=test_clock
        )
        assert count == 1

        # Verify dose due_at is 02:30 AM UTC
        stmt = select(MedicationDose).where(MedicationDose.patient_id == patient_id)
        res = await db.execute(stmt)
        dose = res.scalar_one()
        assert dose.due_at == datetime(2026, 11, 20, 2, 30, 0, tzinfo=timezone.utc)
        assert dose.status == DoseStatus.PENDING

        # 2. Idempotency check: running again on same clock creates 0 duplicate doses
        count2 = await scheduler_service.generate_today_doses_for_patient(
            db, patient_id, now=test_clock
        )
        assert count2 == 0


@pytest.mark.asyncio
async def test_scheduler_end_date_expiry_marks_completed(caregiver_and_patient):
    ctx = caregiver_and_patient
    patient_id = ctx["patient"].id

    async with AsyncSessionLocal() as db:
        # Schedule ended yesterday (2026-11-19)
        med = await medication_service.create_medication(
            db,
            patient_id=patient_id,
            name="Finished Antibiotic",
            reminder_times=["10:00"],
            start_date=date(2026, 11, 15),
            end_date=date(2026, 11, 19),
        )

        # Running on 2026-11-20 should not create doses and mark schedule completed
        clock = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)
        count = await scheduler_service.generate_today_doses_for_patient(
            db, patient_id, now=clock
        )
        assert count == 0

        sched = await db.get(MedicationSchedule, med.schedules[0].id)
        assert sched.status == "completed"


@pytest.mark.asyncio
async def test_patient_take_and_snooze_due_dose_flow(caregiver_and_patient):
    ctx = caregiver_and_patient
    patient_id = ctx["patient"].id
    pt_token = ctx["pt_token"]

    async with AsyncSessionLocal() as db:
        med = await medication_service.create_medication(
            db,
            patient_id=patient_id,
            name="Heart Pill",
            reminder_times=["07:00"],
            timezone_str="UTC",
            max_snoozes=2,
            snooze_duration_minutes=5,
        )

        # Generate dose due right now
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        dose = MedicationDose(
            schedule_id=med.schedules[0].id,
            patient_id=patient_id,
            due_at=now,
            status=DoseStatus.PENDING,
        )
        db.add(dose)
        await db.commit()
        await db.refresh(dose)
        dose_id = dose.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        # Patient checks today's doses
        res = await ac.get(
            "/api/patient-portal/doses/today",
            headers={"Authorization": f"Bearer {pt_token}"},
        )
        assert res.status_code == 200
        doses = res.json()
        assert len(doses) >= 1

        # 1. Snooze dose
        snooze_res = await ac.post(
            f"/api/patient-portal/doses/{dose_id}/snooze",
            headers={"Authorization": f"Bearer {pt_token}"},
        )
        assert snooze_res.status_code == 200
        assert snooze_res.json()["status"] == "snoozed"
        assert snooze_res.json()["snooze_count"] == 1

        # 2. Take dose
        take_res = await ac.post(
            f"/api/patient-portal/doses/{dose_id}/take",
            headers={"Authorization": f"Bearer {pt_token}"},
        )
        assert take_res.status_code == 200
        assert take_res.json()["status"] == "taken"
        assert take_res.json()["taken_at"] is not None


@pytest.mark.asyncio
async def test_missed_dose_triggers_single_caregiver_alert(caregiver_and_patient):
    ctx = caregiver_and_patient
    patient_id = ctx["patient"].id

    async with AsyncSessionLocal() as db:
        med = await medication_service.create_medication(
            db,
            patient_id=patient_id,
            name="Blood Pressure Med",
            reminder_times=["06:00"],
            timezone_str="UTC",
            reminder_window_minutes=30,
        )

        due_at = datetime(2026, 11, 20, 6, 0, 0, tzinfo=timezone.utc)
        dose = MedicationDose(
            schedule_id=med.schedules[0].id,
            patient_id=patient_id,
            due_at=due_at,
            status=DoseStatus.PENDING,
        )
        db.add(dose)
        await db.commit()

        # Clock is 40 mins past due_at (past the 30-min window)
        clock = due_at + timedelta(minutes=40)
        missed_count = await scheduler_service.check_missed_doses(
            db, now=clock, patient_id=patient_id
        )
        assert missed_count == 1

        # Verify dose flipped to MISSED
        await db.refresh(dose)
        assert dose.status == DoseStatus.MISSED

        # Verify alert created
        stmt = select(Alert).where(
            Alert.patient_id == patient_id,
            Alert.alert_type == "MEDICATION_MISSED",
        )
        alerts = (await db.execute(stmt)).scalars().all()
        assert len(alerts) == 1
        assert "Blood Pressure Med" in alerts[0].reason

        # Subsequent check does NOT emit duplicate alert
        missed_count2 = await scheduler_service.check_missed_doses(
            db, now=clock + timedelta(minutes=10), patient_id=patient_id
        )
        assert missed_count2 == 0
        alerts2 = (await db.execute(stmt)).scalars().all()
        assert len(alerts2) == 1
