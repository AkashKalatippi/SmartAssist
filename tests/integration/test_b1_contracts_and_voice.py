"""
B1 Regression & Contract Tests:
1. Contract test invoking REAL frontend lib/api.js body serialization in Node against real FastAPI ASGI endpoints.
2. Voice messages newest-first ordering + before_id/limit cursor pagination (has_more, next_before_id, unread_count).
3. Medication dose materialization resilience against existing duplicate rows (MultipleResultsFound fix).
"""

from __future__ import annotations

import io
import json
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import delete, select

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.medication import DoseStatus, Medication, MedicationDose, MedicationSchedule
from app.models.user import User
from app.models.voice_message import VoiceMessage, VoiceMessageSenderRole, VoiceMessageStatus
from app.services import medication_service

REPO_ROOT = Path(__file__).resolve().parents[2]


def _build_real_frontend_request_with_node(endpoint: str, method: str, payload: dict | list | None) -> dict:
    """
    Executes the REAL frontend requestSerializer prepareRequestInit function used by apiFetch
    in Node, guaranteeing backend contract tests verify the exact payload & headers sent by frontend code.
    """
    serializer_uri = (REPO_ROOT / "frontend" / "src" / "lib" / "requestSerializer.js").resolve().as_uri()
    script = f"""
import {{ prepareRequestInit }} from {json.dumps(serializer_uri)};

const opts = {{ method: {json.dumps(method)} }};
const rawPayload = {json.dumps(payload)};
if (rawPayload !== null) {{
  opts.body = rawPayload;
}}
const init = prepareRequestInit(opts, {{ token: 'contract-token' }});
console.log(JSON.stringify({{
  url: {json.dumps(endpoint)},
  method: init.method,
  headers: Object.fromEntries(init.headers.entries()),
  bodyType: init.body === undefined ? 'undefined' : typeof init.body,
  body: init.body === undefined ? null : String(init.body),
}}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.asyncio
async def test_frontend_apifetch_contract_against_fastapi_sos_location_take():
    """
    Reproduces & guards against B1(A): plain-object bodies passed to frontend apiFetch
    must be serialized to valid JSON (never "[object Object]") so FastAPI returns 200/201.
    """
    cg_email = f"b1-contract-cg-{uuid.uuid4().hex[:8]}@example.com"
    pt_email = f"b1-contract-pt-{uuid.uuid4().hex[:8]}@example.com"
    password = "ContractPassword123!"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.post("/api/auth/register", json={"name": "Contract CG", "email": cg_email, "password": password})).status_code == 201
            cg_tok = (await client.post("/api/auth/login", json={"email": cg_email, "password": password})).json()["access_token"]
            cg_headers = {"Authorization": f"Bearer {cg_tok}"}

            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "Contract Patient",
                    "patient_email": pt_email,
                    "password": password,
                    "stay_area_name": "Home",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "radius_meters": 200.0,
                },
                headers=cg_headers,
            )
            assert pt_res.status_code == 201
            patient_id = pt_res.json()["patient"]["id"]

            pt_tok = (await client.post("/api/auth/patient/login", json={"email": pt_email, "password": password})).json()["access_token"]
            pt_headers = {"Authorization": f"Bearer {pt_tok}"}

            # 1. SOS dispatch body produced by real frontend apiFetch
            sos_req = _build_real_frontend_request_with_node(
                "/api/patient-portal/sos", "POST", {"latitude": 12.9716, "longitude": 77.5946}
            )
            sos_resp = await client.post(
                "/api/patient-portal/sos",
                content=sos_req["body"].encode("utf-8"),
                headers={**pt_headers, "Content-Type": sos_req["headers"].get("content-type", "text/plain")},
            )
            assert sos_resp.status_code == 201, f"SOS contract failed with {sos_resp.status_code}: {sos_resp.text}"

            # 2. Bodyless SOS cancel POST produced by real frontend apiFetch
            cancel_req = _build_real_frontend_request_with_node("/api/patient-portal/sos/cancel", "POST", None)
            assert "content-type" not in cancel_req["headers"]
            cancel_resp = await client.post("/api/patient-portal/sos/cancel", headers=pt_headers)
            assert cancel_resp.status_code == 200

            # 3. Patient location body produced by real frontend apiFetch
            loc_req = _build_real_frontend_request_with_node(
                "/api/patient-portal/location",
                "POST",
                {
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "accuracy": 12.0,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "battery_level": 0.77,
                    "is_charging": False,
                    "is_heartbeat": False,
                },
            )
            loc_resp = await client.post(
                "/api/patient-portal/location",
                content=loc_req["body"].encode("utf-8"),
                headers={**pt_headers, "Content-Type": loc_req["headers"].get("content-type", "text/plain")},
            )
            assert loc_resp.status_code == 201, f"Location contract failed: {loc_resp.text}"

    finally:
        async with AsyncSessionLocal() as session:
            if patient_id:
                from app.models.patient import Patient
                p = await session.get(Patient, uuid.UUID(patient_id))
                if p:
                    # delete via patient service or clean SQL
                    pass
        if patient_id:
            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                cg_tok_res = await client.post("/api/auth/login", json={"email": cg_email, "password": password})
                if cg_tok_res.status_code == 200:
                    tok = cg_tok_res.json()["access_token"]
                    await client.delete(f"/api/patients/{patient_id}", headers={"Authorization": f"Bearer {tok}"})
        async with AsyncSessionLocal() as session:
            await session.execute(delete(User).where(User.email.in_([cg_email, pt_email])))
            await session.commit()


@pytest.mark.asyncio
async def test_voice_messages_newest_first_cursor_pagination_and_all_messages_reachable():
    """
    Reproduces & prevents B1(D): verifies conversation endpoint returns newest-first
    with before_id cursor pagination and has_more, so 5+ caregiver messages never get truncated.
    """
    cg_email = f"b1-vm-cg-{uuid.uuid4().hex[:8]}@example.com"
    pt_email = f"b1-vm-pt-{uuid.uuid4().hex[:8]}@example.com"
    password = "VoicePassword123!"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.post("/api/auth/register", json={"name": "Voice CG", "email": cg_email, "password": password})).status_code == 201
            cg_tok = (await client.post("/api/auth/login", json={"email": cg_email, "password": password})).json()["access_token"]
            cg_headers = {"Authorization": f"Bearer {cg_tok}"}

            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "Voice Patient",
                    "patient_email": pt_email,
                    "password": password,
                    "stay_area_name": "Home",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "radius_meters": 200.0,
                },
                headers=cg_headers,
            )
            patient_id = pt_res.json()["patient"]["id"]
            pt_tok = (await client.post("/api/auth/patient/login", json={"email": pt_email, "password": password})).json()["access_token"]
            pt_headers = {"Authorization": f"Bearer {pt_tok}"}

            # Send 6 caregiver notes in chronological order
            sent_texts = [f"Caregiver Msg #{i}" for i in range(1, 7)]
            for text_val in sent_texts:
                r = await client.post(
                    f"/api/patients/{patient_id}/voice-messages",
                    data={"text_content": text_val},
                    headers=cg_headers,
                )
                assert r.status_code == 200

            # Also send 1 patient voice note
            audio_payload = b"\x1a\x45\xdf\xa3" + b"webm-test" * 10
            up = await client.post(
                "/api/patient-portal/voice-messages",
                data={"duration_seconds": "4.0"},
                files={"audio_file": ("note.webm", io.BytesIO(audio_payload), "audio/webm")},
                headers=pt_headers,
            )
            assert up.status_code == 200
            patient_msg_id = up.json()["id"]

            # Fetch page 1 (limit=3) -> MUST return paginated structure with newest 3 messages
            p1 = await client.get("/api/patient-portal/voice-messages?limit=3", headers=pt_headers)
            assert p1.status_code == 200
            body1 = p1.json()
            assert isinstance(body1, dict), "Expected paginated dict { items, has_more, next_before_id, unread_count }"
            assert body1["has_more"] is True
            assert len(body1["items"]) == 3
            assert body1["next_before_id"] is not None
            # Unread count should include the 6 caregiver messages for patient
            assert body1["unread_count"] == 6

            # First item must be patient's newest upload, followed by Caregiver Msg #6 and #5
            assert body1["items"][0]["id"] == patient_msg_id
            assert body1["items"][1]["text_content"] == "Caregiver Msg #6"
            assert body1["items"][2]["text_content"] == "Caregiver Msg #5"

            # Fetch page 2 using cursor before_id
            p2 = await client.get(
                f"/api/patient-portal/voice-messages?limit=3&before_id={body1['next_before_id']}",
                headers=pt_headers,
            )
            assert p2.status_code == 200
            body2 = p2.json()
            assert [m["text_content"] for m in body2["items"]] == [
                "Caregiver Msg #4",
                "Caregiver Msg #3",
                "Caregiver Msg #2",
            ]
            assert body2["has_more"] is True

            # Fetch page 3
            p3 = await client.get(
                f"/api/patient-portal/voice-messages?limit=3&before_id={body2['next_before_id']}",
                headers=pt_headers,
            )
            assert p3.status_code == 200
            body3 = p3.json()
            assert [m["text_content"] for m in body3["items"]] == ["Caregiver Msg #1"]
            assert body3["has_more"] is False

            # Mark one caregiver message listened -> unread count decrements to 5
            cg_msg_id = body1["items"][1]["id"]
            listen_res = await client.post(f"/api/patient-portal/voice-messages/{cg_msg_id}/listened", headers=pt_headers)
            assert listen_res.status_code == 200
            p1_after = await client.get("/api/patient-portal/voice-messages?limit=3", headers=pt_headers)
            assert p1_after.json()["unread_count"] == 5

            # Caregiver endpoint supports same pagination & authenticated audio stream
            cg_p1 = await client.get(f"/api/patients/{patient_id}/voice-messages?limit=3", headers=cg_headers)
            assert cg_p1.status_code == 200
            assert len(cg_p1.json()["items"]) == 3
            assert cg_p1.json()["unread_count"] == 1  # 1 unlistened patient note

            # Verify unauthenticated audio fails 401 and authenticated succeeds 200
            unauth_audio = await client.get(f"/api/patients/{patient_id}/voice-messages/{patient_msg_id}/audio")
            assert unauth_audio.status_code == 401
            auth_audio = await client.get(
                f"/api/patients/{patient_id}/voice-messages/{patient_msg_id}/audio",
                headers=cg_headers,
            )
            assert auth_audio.status_code == 200
            assert auth_audio.content == audio_payload

            # Verify HTTP Range 206 Partial Content support
            range_audio = await client.get(
                f"/api/patients/{patient_id}/voice-messages/{patient_msg_id}/audio",
                headers={**cg_headers, "Range": "bytes=0-9"},
            )
            assert range_audio.status_code == 206
            assert range_audio.content == audio_payload[:10]
            assert range_audio.headers["content-range"] == f"bytes 0-9/{len(audio_payload)}"
            assert range_audio.headers["content-length"] == "10"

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
            await session.execute(delete(User).where(User.email.in_([cg_email, pt_email])))
            await session.commit()


@pytest.mark.asyncio
async def test_materialize_doses_resilient_when_duplicate_doses_exist():
    """
    Reproduces & prevents B1(F): background scheduler crashed with
    'Multiple rows were found when one or none was required' when >1 dose existed within 45 min.
    """
    cg_email = f"b1-med-cg-{uuid.uuid4().hex[:8]}@example.com"
    pt_email = f"b1-med-pt-{uuid.uuid4().hex[:8]}@example.com"
    password = "MedPassword123!"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.post("/api/auth/register", json={"name": "Med CG", "email": cg_email, "password": password})
            cg_tok = (await client.post("/api/auth/login", json={"email": cg_email, "password": password})).json()["access_token"]
            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "Med Patient",
                    "patient_email": pt_email,
                    "password": password,
                    "stay_area_name": "Home",
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "radius_meters": 200.0,
                },
                headers={"Authorization": f"Bearer {cg_tok}"},
            )
            patient_id = pt_res.json()["patient"]["id"]

            now = datetime.now(timezone.utc)
            hm = f"{now.hour:02d}:{now.minute:02d}"
            med_res = await client.post(
                f"/api/patients/{patient_id}/medications",
                json={
                    "name": "Vitamin D",
                    "form": "tablet",
                    "reminder_times": [hm],
                    "days_of_week": "ALL",
                    "timezone": "UTC",
                },
                headers={"Authorization": f"Bearer {cg_tok}"},
            )
            assert med_res.status_code == 201
            sched_id = uuid.UUID(med_res.json()["schedules"][0]["id"])

        async with AsyncSessionLocal() as session:
            # Force two doses inside the 45-minute window
            due1 = datetime(now.year, now.month, now.day, now.hour, now.minute, 0, tzinfo=timezone.utc)
            session.add(MedicationDose(schedule_id=sched_id, patient_id=uuid.UUID(patient_id), due_at=due1, status=DoseStatus.PENDING))
            session.add(MedicationDose(schedule_id=sched_id, patient_id=uuid.UUID(patient_id), due_at=due1 + timedelta(minutes=5), status=DoseStatus.PENDING))
            await session.commit()

            # Must not raise MultipleResultsFound
            created = await medication_service.materialize_doses_for_date(
                session, uuid.UUID(patient_id), now.date(), now_utc=now
            )
            assert created == 0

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
            await session.execute(delete(User).where(User.email.in_([cg_email, pt_email])))
            await session.commit()
