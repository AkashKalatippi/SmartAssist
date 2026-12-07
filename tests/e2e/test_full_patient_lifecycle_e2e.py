"""
T13 End-to-End Test: Full Patient Lifecycle Integration Test.
Exercises the entire lifecycle against live Neon PostgreSQL:
Add patient -> Safe Zone -> Login -> Location + Battery -> Geofence Exit ->
Alert & Acknowledge -> Medication Schedule & Dose -> SOS Trigger & Cancel ->
Voice Note Exchange -> Archive -> Restore -> Cascade Permanent Delete.
"""

import io
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.alert import Alert, AlertStatus
from app.models.location import Location
from app.models.medication import Medication, MedicationDose
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.safe_zone import SafeZone
from app.models.sos_event import SOSEvent
from app.models.user import User, UserRole
from app.models.voice_message import VoiceMessage
from app.services.security import create_access_token, hash_password


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_full_patient_lifecycle_end_to_end():
    caregiver_email = f"e2e_cg_{uuid.uuid4().hex[:8]}@example.com"
    patient_email = f"e2e_pt_{uuid.uuid4().hex[:8]}@example.com"
    plain_password = "SecurePassword123!"

    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Caregiver Registration & Authentication
        reg_res = await client.post(
            "/api/auth/register",
            json={
                "name": "Dr. Sarah Caregiver",
                "email": caregiver_email,
                "password": plain_password,
            },
        )
        assert reg_res.status_code == 201

        login_res = await client.post(
            "/api/auth/login",
            json={
                "email": caregiver_email,
                "password": plain_password,
            },
        )
        assert login_res.status_code == 200
        cg_token = login_res.json()["access_token"]
        cg_headers = {"Authorization": f"Bearer {cg_token}"}

        # 2. Caregiver adds Patient with Credentials
        pt_create_res = await client.post(
            "/api/patients/with-account",
            json={
                "name": "E2E Arthur Pendelton",
                "date_of_birth": "1948-06-15",
                "gender": "male",
                "patient_email": patient_email,
                "password": plain_password,
                "stay_area_name": "Home Residence",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "radius_meters": 25.0,
            },
            headers=cg_headers,
        )
        assert pt_create_res.status_code == 201
        pt_data = pt_create_res.json()
        patient_id = pt_data["patient"]["id"]
        assert pt_data["email"] == patient_email

        # 3. Patient logs into Patient Portal
        pt_login_res = await client.post(
            "/api/auth/patient/login",
            json={
                "email": patient_email,
                "password": plain_password,
            },
        )
        assert pt_login_res.status_code == 200
        pt_token = pt_login_res.json()["access_token"]
        pt_headers = {"Authorization": f"Bearer {pt_token}"}

        # 4. Patient shares safe location inside safe zone (90% battery)
        loc_res1 = await client.post(
            "/api/patient-portal/location",
            json={
                "latitude": 12.9716,
                "longitude": 77.5946,
                "accuracy": 8.0,
                "timestamp": (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat(),
                "battery_level": 0.90,
                "is_charging": False,
            },
            headers=pt_headers,
        )
        assert loc_res1.status_code == 201

        # 5. Caregiver verifies tracking status (ACTIVE, INSIDE)
        track_res = await client.get(
            f"/api/patients/{patient_id}/location/latest",
            headers=cg_headers,
        )
        assert track_res.status_code == 200
        track_data = track_res.json()
        assert track_data["status"] == "ACTIVE"
        assert track_data["latest_location"]["battery_level"] == 0.90

        # 6. Patient moves outside safe area (12.9720, 77.5946 is 44m away at walking pace)
        loc_res2 = await client.post(
            "/api/patient-portal/location",
            json={
                "latitude": 12.9720,
                "longitude": 77.5946,
                "accuracy": 10.0,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "battery_level": 0.88,
                "is_charging": False,
            },
            headers=pt_headers,
        )
        assert loc_res2.status_code == 201

        # 7. Caregiver inspects alerts (LEFT_SAFE_ZONE generated) and acknowledges it
        alerts_res = await client.get(
            f"/api/patients/{patient_id}/alerts",
            headers=cg_headers,
        )
        assert alerts_res.status_code == 200
        raw_alerts = alerts_res.json()
        alerts_list = raw_alerts.get("items", raw_alerts) if isinstance(raw_alerts, dict) else raw_alerts
        geofence_alerts = [a for a in alerts_list if a["alert_type"] in ("LEFT_SAFE_ZONE", "GEOFENCE_EXIT")]
        assert len(geofence_alerts) >= 1
        geofence_alert = geofence_alerts[0]
        alert_id = geofence_alert["id"]

        ack_res = await client.patch(
            f"/api/patients/{patient_id}/alerts/{alert_id}",
            json={"status": "ACKNOWLEDGED"},
            headers=cg_headers,
        )
        assert ack_res.status_code == 200
        assert ack_res.json()["status"] == "ACKNOWLEDGED"

        # 8. Caregiver creates Medication Schedule
        med_res = await client.post(
            f"/api/patients/{patient_id}/medications",
            json={
                "name": "Donepezil",
                "form": "tablet",
                "dosage_notes": "10mg with evening meal",
                "instructions": "Take with water",
                "reminder_times": ["09:00", "20:00"],
                "days_of_week": "ALL",
                "duration_days": 30,
            },
            headers=cg_headers,
        )
        assert med_res.status_code == 201

        # 9. Patient retrieves today's doses and confirms one as taken
        doses_res = await client.get(
            "/api/patient-portal/doses/today",
            headers=pt_headers,
        )
        assert doses_res.status_code == 200
        doses = doses_res.json()
        assert len(doses) >= 1
        dose_id = doses[0]["id"]

        take_res = await client.post(
            f"/api/patient-portal/doses/{dose_id}/take",
            headers=pt_headers,
        )
        assert take_res.status_code == 200
        assert take_res.json()["status"] == "taken"

        # 10. Patient triggers SOS Distress
        sos_res = await client.post(
            "/api/patient-portal/sos",
            json={"latitude": 12.9850, "longitude": 77.5946},
            headers=pt_headers,
        )
        assert sos_res.status_code == 201
        sos_event_id = sos_res.json()["id"]

        # 11. Patient self-cancels SOS within cancellation window
        cancel_res = await client.post(
            "/api/patient-portal/sos/cancel",
            headers=pt_headers,
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        # 12. Patient uploads a Voice Note for caretaker
        audio_payload = b"\x1a\x45\xdf\xa3" + b"mock-webm-bytes" * 50
        files = {"audio_file": ("patient_note.webm", io.BytesIO(audio_payload), "audio/webm")}
        vm_res = await client.post(
            "/api/patient-portal/voice-messages",
            data={"duration_seconds": "12.5"},
            files=files,
            headers=pt_headers,
        )
        assert vm_res.status_code == 200
        msg_id = vm_res.json()["id"]

        # Caregiver listens to patient voice message
        cg_vm_res = await client.get(
            f"/api/patients/{patient_id}/voice-messages",
            headers=cg_headers,
        )
        assert cg_vm_res.status_code == 200
        assert len(cg_vm_res.json()["items"]) >= 1

        mark_listened_res = await client.post(
            f"/api/patients/{patient_id}/voice-messages/{msg_id}/listened",
            headers=cg_headers,
        )
        assert mark_listened_res.status_code == 200
        assert mark_listened_res.json()["status"] == "LISTENED"

        # Caregiver replies with Speech Note
        reply_res = await client.post(
            f"/api/patients/{patient_id}/voice-messages",
            data={"text_content": "I am on my way, sit tight!"},
            headers=cg_headers,
        )
        assert reply_res.status_code == 200

        # 13. Caregiver archives patient
        archive_res = await client.patch(
            f"/api/patients/{patient_id}/status",
            json={"status": "ARCHIVED"},
            headers=cg_headers,
        )
        assert archive_res.status_code == 200
        assert archive_res.json()["status"] == "ARCHIVED"

        # 14. Caregiver restores patient
        restore_res = await client.patch(
            f"/api/patients/{patient_id}/status",
            json={"status": "ACTIVE"},
            headers=cg_headers,
        )
        assert restore_res.status_code == 200
        assert restore_res.json()["status"] == "ACTIVE"

        # 15. Caregiver permanently deletes patient (cascade deletion)
        del_res = await client.delete(
            f"/api/patients/{patient_id}",
            headers=cg_headers,
        )
        assert del_res.status_code == 200
        assert del_res.json()["action"] == "deleted"

        # 16. Verify complete cascade cleanup in database
        async with AsyncSessionLocal() as session:
            p_check = await session.get(Patient, uuid.UUID(patient_id))
            assert p_check is None

            # Verify locations cascade deleted
            locs = await session.execute(
                select(Location).where(Location.patient_id == uuid.UUID(patient_id))
            )
            assert len(locs.scalars().all()) == 0

            # Verify safe zones cascade deleted
            szs = await session.execute(
                select(SafeZone).where(SafeZone.patient_id == uuid.UUID(patient_id))
            )
            assert len(szs.scalars().all()) == 0

            # Verify alerts cascade deleted
            alts = await session.execute(
                select(Alert).where(Alert.patient_id == uuid.UUID(patient_id))
            )
            assert len(alts.scalars().all()) == 0

            # Verify medications cascade deleted
            meds = await session.execute(
                select(Medication).where(Medication.patient_id == uuid.UUID(patient_id))
            )
            assert len(meds.scalars().all()) == 0

            # Verify voice messages cascade deleted
            vms = await session.execute(
                select(VoiceMessage).where(VoiceMessage.patient_id == uuid.UUID(patient_id))
            )
            assert len(vms.scalars().all()) == 0

            # Clean up caregiver user
            cg_user = await session.execute(
                select(User).where(User.email == caregiver_email)
            )
            u = cg_user.scalar_one_or_none()
            if u:
                await session.delete(u)
                await session.commit()
