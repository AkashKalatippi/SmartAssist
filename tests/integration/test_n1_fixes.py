"""
N1 Regression Tests:
- N1-A: AAC/M4A voice note upload & streaming
- N1-B: Server-driven read state (read_at separate from listened_at) + UserNotification sync
- N1-C: Transition-based geofence state machine with frozen clock, hysteresis, snooze, and return
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.alert import Alert, AlertStatus
from app.models.location import Location
from app.models.patient import Patient
from app.models.user_notification import UserNotification
from app.services import geofence_service


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


async def _setup_caregiver_and_patient(client: AsyncClient):
    cg_email = f"n1-cg-{uuid.uuid4()}@example.com"
    await client.post(
        "/api/auth/register",
        json={"name": "N1 Caregiver", "email": cg_email, "password": "Password123!"},
    )
    cg_login = await client.post("/api/auth/login", json={"email": cg_email, "password": "Password123!"})
    cg_tok = cg_login.json()["access_token"]
    cg_headers = {"Authorization": f"Bearer {cg_tok}"}

    pt_email = f"n1-pt-{uuid.uuid4()}@example.com"
    created = await client.post(
        "/api/patients/with-account",
        json={
            "name": "N1 Patient",
            "patient_email": pt_email,
            "password": "Password123!",
            "stay_area_name": "Home",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "radius_meters": 200.0,
        },
        headers=cg_headers,
    )
    assert created.status_code == 201, created.text
    pid = created.json()["patient"]["id"]

    pt_login = await client.post("/api/auth/patient/login", json={"email": pt_email, "password": "Password123!"})
    pt_tok = pt_login.json()["access_token"]
    pt_headers = {"Authorization": f"Bearer {pt_tok}"}
    return pid, cg_headers, pt_headers


async def test_n1a_aac_m4a_voice_upload_and_stream(client):
    pid, cg_headers, pt_headers = await _setup_caregiver_and_patient(client)
    try:
        fake_m4a = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\xaa" * 64
        up = await client.post(
            "/api/patient-portal/voice-messages",
            files={"audio_file": ("note.m4a", fake_m4a, "audio/mp4")},
            data={"duration_seconds": "2.5"},
            headers=pt_headers,
        )
        assert up.status_code == 200, up.text
        msg_id = up.json()["id"]
        assert up.json()["mime_type"] == "audio/mp4"

        stream_cg = await client.get(f"/api/patients/{pid}/voice-messages/{msg_id}/audio", headers=cg_headers)
        assert stream_cg.status_code == 200
        assert stream_cg.headers["content-type"].startswith("audio/mp4")
        assert stream_cg.content == fake_m4a
    finally:
        await client.delete(f"/api/patients/{pid}", headers=cg_headers)


async def test_n1b_server_driven_read_state_and_notification_sync(client):
    pid, cg_headers, pt_headers = await _setup_caregiver_and_patient(client)
    try:
        # Caregiver sends 3 text notes
        sent_ids = []
        for i in range(3):
            res = await client.post(
                f"/api/patients/{pid}/voice-messages",
                data={"text_content": f"Check-in note {i}"},
                headers=cg_headers,
            )
            assert res.status_code == 200, res.text
            sent_ids.append(res.json()["id"])

        # Patient lists messages -> unread_count == 3, read_at is None
        pt_list = await client.get("/api/patient-portal/voice-messages", headers=pt_headers)
        assert pt_list.status_code == 200
        assert pt_list.json()["unread_count"] == 3
        assert all(m["read_at"] is None for m in pt_list.json()["items"])

        # Patient marks all 3 as read via up_to_id
        read_res = await client.post(
            "/api/patient-portal/voice-messages/read",
            json={"up_to_id": sent_ids[-1]},
            headers=pt_headers,
        )
        assert read_res.status_code == 200, read_res.text
        assert read_res.json()["marked_count"] == 3
        assert read_res.json()["unread_count"] == 0

        # Verify read_at is set while listened_at remains None (separate fields)
        pt_list_after = await client.get("/api/patient-portal/voice-messages", headers=pt_headers)
        assert pt_list_after.json()["unread_count"] == 0
        for item in pt_list_after.json()["items"]:
            assert item["read_at"] is not None
            assert item["listened_at"] is None

        # Verify matching UserNotification rows for patient are marked read
        async with AsyncSessionLocal() as db:
            unreads = (
                await db.execute(
                    select(UserNotification).where(
                        UserNotification.patient_id == uuid.UUID(pid),
                        UserNotification.category == "voice_message",
                        UserNotification.read_at.is_(None),
                    )
                )
            ).scalars().all()
            assert len(unreads) == 0
    finally:
        await client.delete(f"/api/patients/{pid}", headers=cg_headers)


async def test_n1c_geofence_state_machine_frozen_clock_hysteresis_and_snooze(client):
    pid, cg_headers, pt_headers = await _setup_caregiver_and_patient(client)
    try:
        base_time = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
        patient_uuid = uuid.UUID(pid)

        async with AsyncSessionLocal() as db:
            # 1. Start clearly INSIDE (center 12.9716, 77.5946)
            loc1 = Location(
                patient_id=patient_uuid,
                latitude=12.9716,
                longitude=77.5946,
                accuracy=5.0,
                timestamp=base_time,
            )
            db.add(loc1)
            await db.commit()
            snap1 = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
                db, patient_uuid, loc1, now_override=base_time
            )
            assert snap1["geofence_status"] == "INSIDE"

            # 2. Boundary jitter (+206m, only 6m outside 200m radius, within 15m hysteresis) -> stays INSIDE
            loc2 = Location(
                patient_id=patient_uuid,
                latitude=12.97345,
                longitude=77.5946,
                accuracy=5.0,
                timestamp=base_time + timedelta(seconds=5),
            )
            db.add(loc2)
            await db.commit()
            snap2 = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
                db, patient_uuid, loc2, now_override=base_time + timedelta(seconds=5)
            )
            assert snap2["geofence_status"] == "INSIDE"

            # 3. Real exit (+400m from center) -> transitions INSIDE -> OUTSIDE, creates ONE alert
            loc3 = Location(
                patient_id=patient_uuid,
                latitude=12.9752,
                longitude=77.5946,
                accuracy=5.0,
                timestamp=base_time + timedelta(minutes=1),
            )
            db.add(loc3)
            await db.commit()
            snap3 = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
                db, patient_uuid, loc3, now_override=base_time + timedelta(minutes=1)
            )
            assert snap3["geofence_status"] == "OUTSIDE"

            # 4. Stay outside for 12 minutes -> STILL only ONE GEOFENCE_EXIT alert, updated in place
            for m in (3, 6, 9, 13):
                loc_m = Location(
                    patient_id=patient_uuid,
                    latitude=12.9753,
                    longitude=77.5946,
                    accuracy=5.0,
                    timestamp=base_time + timedelta(minutes=m),
                )
                db.add(loc_m)
                await db.commit()
                snap_m = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
                    db, patient_uuid, loc_m, now_override=base_time + timedelta(minutes=m)
                )
                assert snap_m["geofence_status"] == "OUTSIDE"

            exits = (
                await db.execute(
                    select(Alert).where(
                        Alert.patient_id == patient_uuid,
                        Alert.alert_type == "GEOFENCE_EXIT",
                    )
                )
            ).scalars().all()
            assert len(exits) == 1
            assert "12 min" in exits[0].reason
            assert exits[0].status == AlertStatus.ACTIVE

        # 5. Patient taps "I know, going home" snooze
        snooze_res = await client.post("/api/patient-portal/geofence/snooze", headers=pt_headers)
        assert snooze_res.status_code == 200
        assert snooze_res.json()["snoozed_until"]

        # 6. Return clearly inside -> resolves GEOFENCE_EXIT & creates ONE RETURNED_TO_SAFE_ZONE alert
        async with AsyncSessionLocal() as db:
            loc_ret = Location(
                patient_id=patient_uuid,
                latitude=12.9716,
                longitude=77.5946,
                accuracy=5.0,
                timestamp=base_time + timedelta(minutes=15),
            )
            db.add(loc_ret)
            await db.commit()
            snap_ret = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
                db, patient_uuid, loc_ret, now_override=base_time + timedelta(minutes=15)
            )
            assert snap_ret["geofence_status"] == "INSIDE"

            exits_after = (
                await db.execute(
                    select(Alert).where(
                        Alert.patient_id == patient_uuid,
                        Alert.alert_type == "GEOFENCE_EXIT",
                    )
                )
            ).scalars().all()
            assert exits_after[0].status == AlertStatus.RESOLVED

            returns = (
                await db.execute(
                    select(Alert).where(
                        Alert.patient_id == patient_uuid,
                        Alert.alert_type == "RETURNED_TO_SAFE_ZONE",
                    )
                )
            ).scalars().all()
            assert len(returns) == 1
    finally:
        await client.delete(f"/api/patients/{pid}", headers=cg_headers)
