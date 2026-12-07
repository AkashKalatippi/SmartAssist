"""
Integration tests for Milestone T7: SOS Cancellation, Grace Window & Caregiver Banner
Tests against live Neon PostgreSQL database.
"""

import uuid
from datetime import datetime, timezone
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.sos_event import SOSEvent
from app.models.user import User, UserRole
from app.services import alert_service, sos_service
from app.services.security import create_access_token, hash_password


@pytest_asyncio.fixture
async def caregiver_and_patient_t7():
    async with AsyncSessionLocal() as db:
        # Create caregiver user
        cg_user = User(
            email=f"cg_sos_{uuid.uuid4().hex[:8]}@example.com",
            name="SOS Caregiver",
            password_hash=hash_password("password123"),
            role=UserRole.CAREGIVER,
            is_active=True,
        )
        db.add(cg_user)
        await db.flush()

        # Create patient
        pt = Patient(
            name="Test SOS Patient",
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
            email=f"pt_sos_{uuid.uuid4().hex[:8]}@example.com",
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

        yield {
            "caregiver": cg_user,
            "patient": pt,
            "patient_user": pt_user,
            "cg_token": cg_token,
            "pt_token": pt_token,
        }

        # Cleanup
        async with AsyncSessionLocal() as cleanup_db:
            from app.models.notification_log import NotificationLog
            await cleanup_db.execute(NotificationLog.__table__.delete().where(NotificationLog.patient_id == pt.id))
            await cleanup_db.execute(SOSEvent.__table__.delete().where(SOSEvent.patient_id == pt.id))
            await cleanup_db.execute(Alert.__table__.delete().where(Alert.patient_id == pt.id))
            await cleanup_db.execute(PatientCaregiver.__table__.delete().where(PatientCaregiver.patient_id == pt.id))
            await cleanup_db.execute(Patient.__table__.delete().where(Patient.id == pt.id))
            await cleanup_db.execute(User.__table__.delete().where(User.id.in_([cg_user.id, pt_user.id])))
            await cleanup_db.commit()


@pytest.mark.asyncio
async def test_sos_lifecycle_and_post_dispatch_cancellation(caregiver_and_patient_t7):
    """
    T7 Requirement:
    - Patient triggers SOS -> active SOSEvent and CRITICAL alert created
    - Patient can cancel post-dispatch ('I'm OK - cancel SOS')
    - Cancelling marks SOSEvent 'cancelled', resolves active SOS alert, creates SOS_CANCELLED audit alert
    - Subsequent cancellation returns 404
    """
    ctx = caregiver_and_patient_t7
    patient_id = ctx["patient"].id
    patient_token = ctx["pt_token"]
    patient_headers = {"Authorization": f"Bearer {patient_token}"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Check no active SOS initially
        active_resp = await client.get(
            "/api/patient-portal/sos/active",
            headers=patient_headers,
        )
        assert active_resp.status_code == 200
        assert active_resp.json() is None

        # 2. Patient triggers SOS
        trigger_resp = await client.post(
            "/api/patient-portal/sos",
            headers=patient_headers,
            json={"latitude": 12.9716, "longitude": 77.5946},
        )
        assert trigger_resp.status_code == 201
        data = trigger_resp.json()
        assert data["status"] == "active"
        assert data["latitude"] == 12.9716

        # Verify active SOS alert was created in DB
        async with AsyncSessionLocal() as db:
            alert_stmt = select(Alert).where(
                Alert.patient_id == patient_id,
                Alert.alert_type == "SOS",
                Alert.status == AlertStatus.ACTIVE,
            )
            active_alert = (await db.execute(alert_stmt)).scalar_one_or_none()
            assert active_alert is not None
            assert active_alert.severity == AlertSeverity.CRITICAL

        # 3. Patient calls cancel ('I'm OK - cancel SOS') post-dispatch
        cancel_resp = await client.post(
            "/api/patient-portal/sos/cancel",
            headers=patient_headers,
        )
        assert cancel_resp.status_code == 200
        cancelled_data = cancel_resp.json()
        assert cancelled_data["status"] == "cancelled"
        assert cancelled_data["cancelled_at"] is not None

        # Verify database state: original SOS alert resolved, audit alert created
        async with AsyncSessionLocal() as db:
            alert_stmt = select(Alert).where(
                Alert.patient_id == patient_id,
                Alert.alert_type == "SOS",
            )
            sos_alert = (await db.execute(alert_stmt)).scalar_one_or_none()
            assert sos_alert.status == AlertStatus.RESOLVED

            # Verify SOS_CANCELLED audit alert
            cancel_alert_stmt = select(Alert).where(
                Alert.patient_id == patient_id,
                Alert.alert_type == "SOS_CANCELLED",
            )
            cancel_alert = (await db.execute(cancel_alert_stmt)).scalar_one_or_none()
            assert cancel_alert is not None
            assert cancel_alert.severity == AlertSeverity.LOW

        # 4. Subsequent cancel returns 404 because no active SOS exists
        second_cancel_resp = await client.post(
            "/api/patient-portal/sos/cancel",
            headers=patient_headers,
        )
        assert second_cancel_resp.status_code == 404


@pytest.mark.asyncio
async def test_caregiver_resolves_sos_event_and_bidirectional_sync(caregiver_and_patient_t7):
    """
    Test caregiver resolution via /api/patients/{id}/sos/{sos_id}/resolve
    and verify bidirectional sync when alert status is updated to RESOLVED.
    """
    ctx = caregiver_and_patient_t7
    patient_id = ctx["patient"].id
    caregiver_token = ctx["cg_token"]
    caregiver_headers = {"Authorization": f"Bearer {caregiver_token}"}

    # Trigger SOS via service
    async with AsyncSessionLocal() as db:
        event = await sos_service.trigger_sos(
            db,
            patient_id=patient_id,
            latitude=13.0827,
            longitude=80.2707,
        )
        sos_event_id = event.id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Caregiver resolves SOS via SOS resolve endpoint
        resolve_resp = await client.post(
            f"/api/patients/{patient_id}/sos/{sos_event_id}/resolve",
            headers=caregiver_headers,
        )
        assert resolve_resp.status_code == 200
        res_data = resolve_resp.json()
        assert res_data["status"] == "resolved"
        assert res_data["resolved_at"] is not None

        # Verify corresponding SOS alert is RESOLVED
        async with AsyncSessionLocal() as db:
            active_alert = await alert_service.get_active_alert(db, patient_id, "SOS")
            assert active_alert is None

        # 2. Test bidirectional sync: Trigger new SOS, resolve via alert PATCH
        async with AsyncSessionLocal() as db:
            event2 = await sos_service.trigger_sos(
                db,
                patient_id=patient_id,
                latitude=13.0827,
                longitude=80.2707,
            )
            event2_id = event2.id
            alert2 = await alert_service.get_active_alert(db, patient_id, "SOS")
            assert alert2 is not None

            # Resolve alert directly via alert service
            await alert_service.update_alert_status(db, alert2, AlertStatus.RESOLVED)

            # Check that event2 is now resolved in DB
            stmt = select(SOSEvent).where(SOSEvent.id == event2_id)
            ev2_db = (await db.execute(stmt)).scalar_one()
            assert ev2_db.status == "resolved"
            assert ev2_db.resolved_at is not None
