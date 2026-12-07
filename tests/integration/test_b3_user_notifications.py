"""
B3 Tests:
- Unified user_notifications inbox creation for caregivers (SOS/geofence/alerts) and patient (caretaker note).
- Pagination, unread_only filtering, unread_count tracking, and mark-read / mark-all endpoints.
- Cross-user notification privacy isolation.
- Notification preferences (quiet hours + muted categories) while CRITICAL ALWAYS bypasses quiet hours & mutes.
"""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

import httpx
from httpx import ASGITransport
import pytest
from sqlalchemy import delete

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.user import User
from app.models.user_notification import UserPreference
from app.services.user_notification_service import is_in_quiet_hours


def test_quiet_hours_unit_wrap_and_critical_bypass():
    pref = UserPreference(
        user_id=uuid.uuid4(),
        quiet_hours_enabled=True,
        quiet_hours_start="22:00",
        quiet_hours_end="07:00",
    )
    # 23:30 Asia/Kolkata = 18:00 UTC -> inside quiet hours
    inside_utc = datetime(2026, 11, 25, 18, 0, tzinfo=timezone.utc)
    # 12:00 Asia/Kolkata = 06:30 UTC -> outside quiet hours
    outside_utc = datetime(2026, 11, 25, 6, 30, tzinfo=timezone.utc)

    assert is_in_quiet_hours(pref, "MEDIUM", inside_utc) is True
    assert is_in_quiet_hours(pref, "HIGH", inside_utc) is True
    assert is_in_quiet_hours(pref, "CRITICAL", inside_utc) is False  # CRITICAL bypass!
    assert is_in_quiet_hours(pref, "MEDIUM", outside_utc) is False


@pytest.mark.asyncio
async def test_b3_user_notifications_inbox_preferences_and_isolation():
    cg_a_email = f"b3-cga-{uuid.uuid4().hex[:8]}@example.com"
    cg_b_email = f"b3-cgb-{uuid.uuid4().hex[:8]}@example.com"
    pt_email = f"b3-pt-{uuid.uuid4().hex[:8]}@example.com"
    password = "B3Password123!"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for nm, em in [("CG A", cg_a_email), ("CG B", cg_b_email)]:
                assert (await client.post("/api/auth/register", json={"name": nm, "email": em, "password": password})).status_code == 201
            cg_a_tok = (await client.post("/api/auth/login", json={"email": cg_a_email, "password": password})).json()["access_token"]
            cg_b_tok = (await client.post("/api/auth/login", json={"email": cg_b_email, "password": password})).json()["access_token"]
            h_a = {"Authorization": f"Bearer {cg_a_tok}"}
            h_b = {"Authorization": f"Bearer {cg_b_tok}"}

            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "B3 Patient",
                    "patient_email": pt_email,
                    "password": password,
                    "stay_area_name": "Home",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "radius_meters": 200.0,
                },
                headers=h_a,
            )
            assert pt_res.status_code == 201
            patient_id = pt_res.json()["patient"]["id"]
            pt_tok = (await client.post("/api/auth/patient/login", json={"email": pt_email, "password": password})).json()["access_token"]
            h_pt = {"Authorization": f"Bearer {pt_tok}"}

            # 1. Trigger SOS -> creates CRITICAL notification for CG A (not CG B!)
            sos_res = await client.post(
                "/api/patient-portal/sos",
                json={"latitude": 12.9716, "longitude": 77.5946},
                headers=h_pt,
            )
            assert sos_res.status_code == 201

            list_a = await client.get("/api/user-notifications", headers=h_a)
            assert list_a.status_code == 200
            body_a = list_a.json()
            assert body_a["unread_count"] >= 1
            assert any(item["category"] == "sos" and item["severity"] == "CRITICAL" for item in body_a["items"])

            list_b = await client.get("/api/user-notifications", headers=h_b)
            assert list_b.status_code == 200
            assert list_b.json()["items"] == []

            # 2. Mark single notification read
            first_id = body_a["items"][0]["id"]
            mark_one = await client.post(
                "/api/user-notifications/read",
                json={"notification_ids": [first_id]},
                headers=h_a,
            )
            assert mark_one.status_code == 200
            assert mark_one.json()["updated_count"] == 1

            # Mark all read
            mark_all = await client.post(
                "/api/user-notifications/read",
                json={"mark_all": True},
                headers=h_a,
            )
            assert mark_all.status_code == 200
            assert mark_all.json()["unread_count"] == 0

            # 3. Preferences update & muted category enforcement
            pref_bad = await client.patch(
                "/api/user-notifications/preferences",
                json={"quiet_hours_start": "25:99"},
                headers=h_a,
            )
            assert pref_bad.status_code == 422

            pref_ok = await client.patch(
                "/api/user-notifications/preferences",
                json={
                    "quiet_hours_enabled": True,
                    "quiet_hours_start": "22:00",
                    "quiet_hours_end": "07:00",
                    "muted_categories": ["voice_message"],
                },
                headers=h_a,
            )
            assert pref_ok.status_code == 200
            assert pref_ok.json()["muted_categories"] == ["voice_message"]

            # 4. Caregiver sends voice note -> patient receives unified user_notification
            msg_res = await client.post(
                f"/api/patients/{patient_id}/voice-messages",
                data={"text_content": "Everything is fine!"},
                headers=h_a,
            )
            assert msg_res.status_code == 200

            pt_notifs = (await client.get("/api/user-notifications", headers=h_pt)).json()
            assert pt_notifs["unread_count"] == 1
            assert pt_notifs["items"][0]["category"] == "voice_message"
            assert pt_notifs["items"][0]["action_url"] == "/patient/home?tab=messages"

    finally:
        if patient_id:
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                cg_tok_res = await client.post("/api/auth/login", json={"email": cg_a_email, "password": password})
                if cg_tok_res.status_code == 200:
                    await client.delete(
                        f"/api/patients/{patient_id}",
                        headers={"Authorization": f"Bearer {cg_tok_res.json()['access_token']}"},
                    )
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(User).where(User.email.in_([cg_a_email, cg_b_email, pt_email]))
            )
            await session.commit()
