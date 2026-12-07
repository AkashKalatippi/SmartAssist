"""Integration tests for B4 voice message soft delete and own-message authorization."""

from __future__ import annotations

import uuid

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import delete

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.user import User


@pytest.mark.asyncio
async def test_b4_voice_message_soft_delete_and_ownership_enforcement():
    suffix = uuid.uuid4().hex[:8]
    cg_email = f"b4_cg_{suffix}@example.com"
    other_cg_email = f"b4_other_{suffix}@example.com"
    pt_email = f"b4_pt_{suffix}@example.com"
    password = "TestPassword!123"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for email, name in [(cg_email, "Caregiver B4"), (other_cg_email, "Other CG")]:
                reg = await client.post("/api/auth/register", json={"name": name, "email": email, "password": password})
                assert reg.status_code == 201

            cg_tok = (await client.post("/api/auth/login", json={"email": cg_email, "password": password})).json()["access_token"]
            other_tok = (await client.post("/api/auth/login", json={"email": other_cg_email, "password": password})).json()["access_token"]
            h_cg = {"Authorization": f"Bearer {cg_tok}"}
            h_other = {"Authorization": f"Bearer {other_tok}"}

            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "B4 Voice Patient",
                    "patient_email": pt_email,
                    "password": password,
                    "stay_area_name": "Home",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "radius_meters": 250.0,
                },
                headers=h_cg,
            )
            assert pt_res.status_code == 201
            patient_id = pt_res.json()["patient"]["id"]

            pt_tok = (await client.post("/api/auth/patient/login", json={"email": pt_email, "password": password})).json()["access_token"]
            h_pt = {"Authorization": f"Bearer {pt_tok}"}

            # Caregiver sends a text note and patient uploads an audio note
            cg_msg_res = await client.post(
                f"/api/patients/{patient_id}/voice-messages",
                data={"text_content": "Stay safe inside, visiting at 5pm"},
                headers=h_cg,
            )
            assert cg_msg_res.status_code == 200
            cg_msg_id = cg_msg_res.json()["id"]

            pt_msg_res = await client.post(
                "/api/patient-portal/voice-messages",
                files={"audio_file": ("note.m4a", b"FAKEAUDIO_M4A_DATA", "audio/mp4")},
                data={"duration_seconds": "4"},
                headers=h_pt,
            )
            assert pt_msg_res.status_code == 200
            pt_msg_id = pt_msg_res.json()["id"]

            # Ownership checks: cannot delete the other party's message
            assert (await client.delete(f"/api/patient-portal/voice-messages/{cg_msg_id}", headers=h_pt)).status_code == 403
            assert (await client.delete(f"/api/patients/{patient_id}/voice-messages/{pt_msg_id}", headers=h_cg)).status_code == 403
            assert (await client.delete(f"/api/patients/{patient_id}/voice-messages/{cg_msg_id}", headers=h_other)).status_code == 404

            # Own-message soft delete works on both sides
            del_pt = await client.delete(f"/api/patient-portal/voice-messages/{pt_msg_id}", headers=h_pt)
            assert del_pt.status_code == 200
            assert del_pt.json()["deleted"] is True

            # Caregiver list excludes soft-deleted patient message + resets unread count
            cg_list = (await client.get(f"/api/patients/{patient_id}/voice-messages", headers=h_cg)).json()
            assert cg_list["unread_count"] == 0
            assert [m["id"] for m in cg_list["items"]] == [cg_msg_id]

            # Audio stream returns 404 for deleted message
            assert (await client.get(f"/api/patients/{patient_id}/voice-messages/{pt_msg_id}/audio", headers=h_cg)).status_code == 404

            # Caregiver deletes own text message
            del_cg = await client.delete(f"/api/patients/{patient_id}/voice-messages/{cg_msg_id}", headers=h_cg)
            assert del_cg.status_code == 200
            assert (await client.get(f"/api/patient-portal/voice-messages", headers=h_pt)).json()["items"] == []

    finally:
        if patient_id:
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                cg_tok_res = await client.post("/api/auth/login", json={"email": cg_email, "password": password})
                if cg_tok_res.status_code == 200:
                    await client.delete(
                        f"/api/patients/{patient_id}",
                        headers={"Authorization": f"Bearer {cg_tok_res.json()['access_token']}"},
                    )
        async with AsyncSessionLocal() as session:
            await session.execute(
                delete(User).where(User.email.in_([cg_email, other_cg_email, pt_email]))
            )
            await session.commit()
