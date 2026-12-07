"""Integration tests for B7 product features."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import delete

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.b7_features import Appointment, CheckIn
from app.models.user import User
from app.services.b7_service import run_b7_scheduler_tasks


@pytest.mark.asyncio
async def test_b7_full_product_features_and_rbac():
    suffix = uuid.uuid4().hex[:8]
    owner_email = f"b7_owner_{suffix}@example.com"
    viewer_email = f"b7_viewer_{suffix}@example.com"
    outsider_email = f"b7_out_{suffix}@example.com"
    pt_email = f"b7_pt_{suffix}@example.com"
    password = "TestPassword!123"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for email, name in [
                (owner_email, "Owner B7"),
                (viewer_email, "Viewer B7"),
                (outsider_email, "Outsider B7"),
            ]:
                reg = await client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
                assert reg.status_code == 201

            owner_tok = (await client.post("/api/auth/login", json={"email": owner_email, "password": password})).json()["access_token"]
            viewer_tok = (await client.post("/api/auth/login", json={"email": viewer_email, "password": password})).json()["access_token"]
            outsider_tok = (await client.post("/api/auth/login", json={"email": outsider_email, "password": password})).json()["access_token"]
            h_owner = {"Authorization": f"Bearer {owner_tok}"}
            h_viewer = {"Authorization": f"Bearer {viewer_tok}"}
            h_outsider = {"Authorization": f"Bearer {outsider_tok}"}

            # Create patient
            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "Alice B7",
                    "patient_email": pt_email,
                    "password": password,
                    "stay_area_name": "Home",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "radius_meters": 250.0,
                },
                headers=h_owner,
            )
            assert pt_res.status_code == 201
            patient_id = pt_res.json()["patient"]["id"]

            pt_tok = (await client.post("/api/auth/patient/login", json={"email": pt_email, "password": password})).json()["access_token"]
            h_pt = {"Authorization": f"Bearer {pt_tok}"}

            # 1. Live Share Links
            sl_res = await client.post(
                f"/api/patients/{patient_id}/share-links",
                json={"label": "Family visit", "expires_in_minutes": 60},
                headers=h_owner,
            )
            assert sl_res.status_code == 201
            sl_data = sl_res.json()
            link_id = sl_data["id"]
            raw_share_tok = sl_data["raw_token"]
            assert raw_share_tok

            pub_share = await client.get(f"/api/share/{raw_share_tok}")
            assert pub_share.status_code == 200
            assert pub_share.json()["patient_first_name"] == "Alice"

            list_sl = await client.get(f"/api/patients/{patient_id}/share-links", headers=h_owner)
            assert list_sl.status_code == 200
            assert len(list_sl.json()) == 1

            # 2. Location Ping
            ping_res = await client.post(f"/api/patients/{patient_id}/location-ping", headers=h_owner)
            assert ping_res.status_code == 201
            ping_id = ping_res.json()["id"]

            pt_ping = await client.get("/api/patient-portal/location-pings/pending", headers=h_pt)
            assert pt_ping.status_code == 200
            assert pt_ping.json()["id"] == ping_id

            fulfill_res = await client.post(f"/api/patient-portal/location-pings/{ping_id}/fulfill", headers=h_pt)
            assert fulfill_res.status_code == 200
            assert fulfill_res.json()["fulfilled"] == 1

            # 3. Check-ins
            chk1 = await client.post(
                f"/api/patients/{patient_id}/check-ins",
                json={"prompt_message": "Morning check", "expires_in_minutes": 30},
                headers=h_owner,
            )
            assert chk1.status_code == 201
            chk1_id = chk1.json()["id"]

            pt_chk = await client.get("/api/patient-portal/check-ins/pending", headers=h_pt)
            assert pt_chk.status_code == 200
            assert pt_chk.json()["id"] == chk1_id

            resp1 = await client.post(
                f"/api/patient-portal/check-ins/{chk1_id}/respond",
                json={"status": "CONFIRMED", "note": "Doing great"},
                headers=h_pt,
            )
            assert resp1.status_code == 200
            assert resp1.json()["status"] == "CONFIRMED"

            chk2 = await client.post(
                f"/api/patients/{patient_id}/check-ins",
                json={"prompt_message": "Afternoon check", "expires_in_minutes": 30},
                headers=h_owner,
            )
            chk2_id = chk2.json()["id"]
            resp2 = await client.post(
                f"/api/patient-portal/check-ins/{chk2_id}/respond",
                json={"status": "NEED_HELP", "note": "Lost near park"},
                headers=h_pt,
            )
            assert resp2.status_code == 200
            assert resp2.json()["status"] == "NEED_HELP"

            # 4. Lost-ID QR Card
            card_res = await client.put(
                f"/api/patients/{patient_id}/id-card",
                json={
                    "public_display_name": "Alice B.",
                    "ice_contact_name": "Owner B7",
                    "ice_contact_phone": "+15550001111",
                    "helpful_notes": "Has mild memory loss",
                },
                headers=h_owner,
            )
            assert card_res.status_code == 200
            raw_card_tok = card_res.json()["raw_token"]

            pub_card = await client.get(f"/api/id-card/{raw_card_tok}")
            assert pub_card.status_code == 200
            assert pub_card.json()["public_display_name"] == "Alice B."

            finder = await client.post(
                f"/api/id-card/{raw_card_tok}/found-report",
                json={"finder_name": "Sam", "finder_phone": "+15552223333", "message": "Found at cafe"},
            )
            assert finder.status_code == 201
            assert finder.json()["submitted"] is True

            # 5. Appointments CRUD
            sched_at = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
            appt_create = await client.post(
                f"/api/patients/{patient_id}/appointments",
                json={"title": "Neurology Visit", "location_name": "City Clinic", "scheduled_at": sched_at, "remind_minutes_before": 60},
                headers=h_owner,
            )
            assert appt_create.status_code == 201
            appt_id = appt_create.json()["id"]

            appt_list = await client.get(f"/api/patients/{patient_id}/appointments", headers=h_owner)
            assert appt_list.status_code == 200
            assert len(appt_list.json()) == 1

            appt_patch = await client.patch(
                f"/api/patients/{patient_id}/appointments/{appt_id}",
                json={"status": "COMPLETED"},
                headers=h_owner,
            )
            assert appt_patch.status_code == 200
            assert appt_patch.json()["status"] == "COMPLETED"

            # 6. Emergency Contacts CRUD
            ec_create = await client.post(
                f"/api/patients/{patient_id}/emergency-contacts",
                json={"contact_name": "Dr. Lee", "relationship_to_patient": "Doctor", "phone": "+15559998888", "priority": 1},
                headers=h_owner,
            )
            assert ec_create.status_code == 201
            ec_id = ec_create.json()["id"]

            ec_patch = await client.patch(
                f"/api/patients/{patient_id}/emergency-contacts/{ec_id}",
                json={"phone": "+15557776666"},
                headers=h_owner,
            )
            assert ec_patch.status_code == 200
            assert ec_patch.json()["phone"] == "+15557776666"

            # 7. Timeline & Report
            tl_res = await client.get(f"/api/patients/{patient_id}/timeline", headers=h_owner)
            assert tl_res.status_code == 200
            assert len(tl_res.json()) >= 3

            rep_res = await client.get(f"/api/patients/{patient_id}/report?days=7", headers=h_owner)
            assert rep_res.status_code == 200
            assert rep_res.json()["checkins_confirmed"] == 1
            assert rep_res.json()["checkins_need_help"] == 1

            # 8. Caregiver Collaboration & RBAC (OWNER vs VIEWER vs Outsider)
            inv_res = await client.post(
                f"/api/patients/{patient_id}/caregivers/invite",
                json={"invitee_email": viewer_email, "role": "VIEWER"},
                headers=h_owner,
            )
            assert inv_res.status_code == 201
            inv_token = inv_res.json()["invite_token"]

            # Outsider cannot accept viewer's invite
            bad_accept = await client.post(
                "/api/caregiver-invitations/accept",
                json={"token": inv_token},
                headers=h_outsider,
            )
            assert bad_accept.status_code == 403

            # Viewer accepts
            good_accept = await client.post(
                "/api/caregiver-invitations/accept",
                json={"token": inv_token},
                headers=h_viewer,
            )
            assert good_accept.status_code == 200

            # Viewer can read, but gets 403 on owner-only mutations
            assert (await client.get(f"/api/patients/{patient_id}/share-links", headers=h_viewer)).status_code == 200
            assert (await client.delete(f"/api/patients/{patient_id}/share-links/{link_id}", headers=h_viewer)).status_code == 403
            assert (await client.delete(f"/api/patients/{patient_id}/id-card", headers=h_viewer)).status_code == 403

            # Owner revokes share link & ID card -> public endpoints return 404
            assert (await client.delete(f"/api/patients/{patient_id}/share-links/{link_id}", headers=h_owner)).status_code == 200
            assert (await client.get(f"/api/share/{raw_share_tok}")).status_code == 404

            assert (await client.delete(f"/api/patients/{patient_id}/id-card", headers=h_owner)).status_code == 200
            assert (await client.get(f"/api/id-card/{raw_card_tok}")).status_code == 404

            # Delete appointment and emergency contact
            assert (await client.delete(f"/api/patients/{patient_id}/appointments/{appt_id}", headers=h_owner)).status_code == 200
            assert (await client.delete(f"/api/patients/{patient_id}/emergency-contacts/{ec_id}", headers=h_owner)).status_code == 200

            # 9. Scheduler tasks: overdue check-in + appointment reminder
            now = datetime.now(timezone.utc)
            async with AsyncSessionLocal() as db:
                overdue_chk = CheckIn(
                    id=uuid.uuid4(),
                    patient_id=uuid.UUID(patient_id),
                    prompt_message="Overdue test",
                    status="PENDING",
                    expires_at=now - timedelta(minutes=5),
                    created_at=now - timedelta(minutes=35),
                )
                upcoming_appt = Appointment(
                    id=uuid.uuid4(),
                    patient_id=uuid.UUID(patient_id),
                    title="Soon Appt",
                    scheduled_at=now + timedelta(minutes=20),
                    remind_minutes_before=30,
                    status="SCHEDULED",
                    created_at=now,
                )
                db.add(overdue_chk)
                db.add(upcoming_appt)
                await db.commit()

                sched_stats = await run_b7_scheduler_tasks(db, now=now)
                assert sched_stats["missed_checkins"] >= 1
                assert sched_stats["appointment_reminders"] >= 1

                await db.refresh(overdue_chk)
                assert overdue_chk.status == "MISSED"

    finally:
        if patient_id:
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                owner_tok_res = await client.post("/api/auth/login", json={"email": owner_email, "password": password})
                if owner_tok_res.status_code == 200:
                    await client.delete(
                        f"/api/patients/{patient_id}",
                        headers={"Authorization": f"Bearer {owner_tok_res.json()['access_token']}"},
                    )
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.email.in_([owner_email, viewer_email, outsider_email, pt_email])))
            await db.commit()
