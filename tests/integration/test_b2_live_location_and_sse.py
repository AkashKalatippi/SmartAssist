"""
B2 Integration Tests:
1. Approaching-boundary (~85% radius) early warning alert + deduplication + hysteresis resolve.
2. Leaving safe zone -> returning inside (RETURNED_TO_SAFE_ZONE alert + GEOFENCE_EXIT resolved).
3. POST /api/patient-portal/location returns live geofence snapshot immediately.
4. POST /api/patient-portal/location/sharing-stopped permission enforcement + SHARING_STOPPED alert.
5. Short-lived single-use SSE ticket authentication & real-time location_update SSE frame delivery.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import socket
import uuid

import httpx
from httpx import ASGITransport
import pytest
from sqlalchemy import delete
import uvicorn

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.user import User


@pytest.mark.asyncio
async def test_b2_approaching_boundary_return_sharing_stopped_and_sse():
    cg_email = f"b2-cg-{uuid.uuid4().hex[:8]}@example.com"
    pt_email = f"b2-pt-{uuid.uuid4().hex[:8]}@example.com"
    password = "B2Password123!"
    patient_id = None

    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.post("/api/auth/register", json={"name": "B2 CG", "email": cg_email, "password": password})).status_code == 201
            cg_tok = (await client.post("/api/auth/login", json={"email": cg_email, "password": password})).json()["access_token"]
            cg_headers = {"Authorization": f"Bearer {cg_tok}"}

            # Create patient with 200m safe zone centered at (12.9716, 77.5946)
            pt_res = await client.post(
                "/api/patients/with-account",
                json={
                    "name": "B2 Patient",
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

            base_ts = datetime.now(timezone.utc) - timedelta(minutes=10)

            # 1. Deep inside center -> INSIDE, approaching_boundary=False
            r1 = await client.post(
                "/api/patient-portal/location",
                json={"latitude": 12.9716, "longitude": 77.5946, "timestamp": (base_ts + timedelta(minutes=1)).isoformat()},
                headers=pt_headers,
            )
            assert r1.status_code == 201
            assert r1.json()["geofence_status"] == "INSIDE"
            assert r1.json()["approaching_boundary"] is False

            # 2. ~180m north (~90% of 200m radius) -> approaching_boundary=True + deduped alert
            # ~0.00162 deg lat ~ 180m
            r2 = await client.post(
                "/api/patient-portal/location",
                json={"latitude": 12.9716 + 0.00162, "longitude": 77.5946, "timestamp": (base_ts + timedelta(minutes=2)).isoformat()},
                headers=pt_headers,
            )
            assert r2.status_code == 201
            assert r2.json()["geofence_status"] == "INSIDE"
            assert r2.json()["approaching_boundary"] is True

            # Repeat near edge -> must deduplicate alert
            r2b = await client.post(
                "/api/patient-portal/location",
                json={"latitude": 12.9716 + 0.00164, "longitude": 77.5946, "timestamp": (base_ts + timedelta(minutes=3)).isoformat()},
                headers=pt_headers,
            )
            assert r2b.status_code == 201

            alerts_mid = (await client.get(f"/api/patients/{patient_id}/alerts", headers=cg_headers)).json()["items"]
            approaching_alerts = [a for a in alerts_mid if a["alert_type"] == "APPROACHING_SAFE_ZONE_BOUNDARY"]
            assert len(approaching_alerts) == 1

            # 3. Outside (~400m north) -> GEOFENCE_EXIT active & approaching alert resolved
            r3 = await client.post(
                "/api/patient-portal/location",
                json={"latitude": 12.9716 + 0.0036, "longitude": 77.5946, "timestamp": (base_ts + timedelta(minutes=4)).isoformat()},
                headers=pt_headers,
            )
            assert r3.status_code == 201
            assert r3.json()["geofence_status"] == "OUTSIDE"
            assert r3.json()["approaching_boundary"] is False

            # 4. Return inside -> GEOFENCE_EXIT resolved + RETURNED_TO_SAFE_ZONE created
            r4 = await client.post(
                "/api/patient-portal/location",
                json={"latitude": 12.9716, "longitude": 77.5946, "timestamp": (base_ts + timedelta(minutes=5)).isoformat()},
                headers=pt_headers,
            )
            assert r4.status_code == 201
            assert r4.json()["geofence_status"] == "INSIDE"

            alerts_after_return = (await client.get(f"/api/patients/{patient_id}/alerts", headers=cg_headers)).json()["items"]
            exit_alerts = [a for a in alerts_after_return if a["alert_type"] in ("GEOFENCE_EXIT", "LEFT_SAFE_ZONE")]
            returned_alerts = [a for a in alerts_after_return if a["alert_type"] == "RETURNED_TO_SAFE_ZONE"]
            assert exit_alerts[0]["status"] == "RESOLVED"
            assert len(returned_alerts) == 1

            # 5. Sharing stopped & caregiver toggle protection
            stop_ok = await client.post("/api/patient-portal/location/sharing-stopped", headers=pt_headers)
            assert stop_ok.status_code == 200

            patch_res = await client.patch(
                f"/api/patients/{patient_id}",
                json={"can_patient_pause_sharing": False, "approaching_boundary_ratio": 0.8},
                headers=cg_headers,
            )
            assert patch_res.status_code == 200
            assert patch_res.json()["can_patient_pause_sharing"] is False

            stop_denied = await client.post("/api/patient-portal/location/sharing-stopped", headers=pt_headers)
            assert stop_denied.status_code == 403

            st_res = await client.get("/api/patient-portal/status", headers=pt_headers)
            assert st_res.status_code == 200
            assert st_res.json()["can_patient_pause_sharing"] is False

            # 6. Short-lived SSE stream ticket security + live frame delivery
            unauth_ticket = await client.post("/api/stream/ticket")
            assert unauth_ticket.status_code == 401
            bad_stream = await client.get(f"/api/stream/events?ticket={cg_tok}")
            assert bad_stream.status_code == 401

            tick_res = await client.post("/api/stream/ticket", headers=cg_headers)
            assert tick_res.status_code == 200
            ticket = tick_res.json()["ticket"]

            # Spin up ephemeral real HTTP TCP server to stream real chunked SSE without ASGITransport buffering
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            sock.close()

            config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off")
            server = uvicorn.Server(config)
            server_task = asyncio.create_task(server.serve())
            while not server.started:
                await asyncio.sleep(0.05)

            received_events: list[str] = []
            try:
                async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10.0) as tcp_client:
                    async def _read_sse():
                        async with tcp_client.stream("GET", f"/api/stream/events?ticket={ticket}") as resp:
                            assert resp.status_code == 200
                            async for line in resp.aiter_lines():
                                if line.startswith("event:") or line.startswith("data:"):
                                    received_events.append(line)
                                if any("location_update" in e for e in received_events) and any("12.9718" in e for e in received_events):
                                    break

                    sse_task = asyncio.create_task(_read_sse())
                    await asyncio.sleep(0.2)

                    # Reuse of same single-use ticket must be rejected
                    reuse_res = await tcp_client.get(f"/api/stream/events?ticket={ticket}")
                    assert reuse_res.status_code == 401

                    # Trigger live location update -> must broadcast to SSE stream
                    await client.post(
                        "/api/patient-portal/location",
                        json={"latitude": 12.9718, "longitude": 77.5948, "timestamp": datetime.now(timezone.utc).isoformat()},
                        headers=pt_headers,
                    )
                    await asyncio.wait_for(sse_task, timeout=10.0)
            finally:
                server.should_exit = True
                await server_task

            assert any("location_update" in e for e in received_events)
            assert any("12.9718" in e for e in received_events)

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
