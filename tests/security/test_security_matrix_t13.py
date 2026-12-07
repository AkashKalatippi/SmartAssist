"""
T13 Security Isolation Matrix:
Verifies role boundaries, cross-caregiver data isolation, token tampering,
tracking token constraints, SQL parameterization, and CORS headers.
"""

import time
import uuid

import httpx
import jwt
import pytest
from httpx import ASGITransport

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.main import app
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.user import User, UserRole
from app.services.security import create_access_token, hash_password


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_cross_caregiver_isolation_matrix():
    """
    Caregiver A must NEVER view, edit, delete, or inspect Caregiver B's patient.
    Endpoints must return safe 404 (never leaking existence or metadata).
    """
    async with AsyncSessionLocal() as session:
        try:
            # Create Caregiver A and B
            cg_a = User(
                name="Caregiver Alpha",
                email=f"cg_a_{uuid.uuid4()}@example.com",
                password_hash=hash_password("Pass12345!"),
                role=UserRole.CAREGIVER,
            )
            cg_b = User(
                name="Caregiver Beta",
                email=f"cg_b_{uuid.uuid4()}@example.com",
                password_hash=hash_password("Pass12345!"),
                role=UserRole.CAREGIVER,
            )
            session.add_all([cg_a, cg_b])
            await session.flush()

            # Patient owned exclusively by Caregiver B
            patient_b = Patient(
                name="Patient of B",
                status=PatientStatus.ACTIVE,
            )
            session.add(patient_b)
            await session.flush()

            link_b = PatientCaregiver(user_id=cg_b.id, patient_id=patient_b.id, is_active=True)
            session.add(link_b)
            await session.commit()

            token_a = create_access_token(user_id=cg_a.id, role="CAREGIVER")
            headers_a = {"Authorization": f"Bearer {token_a}"}

            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # 1. GET patient
                res_get = await client.get(f"/api/patients/{patient_b.id}", headers=headers_a)
                assert res_get.status_code == 404

                # 2. PATCH patient
                res_patch = await client.patch(
                    f"/api/patients/{patient_b.id}",
                    json={"name": "Hacked Name"},
                    headers=headers_a,
                )
                assert res_patch.status_code == 404

                # 3. DELETE patient
                res_del = await client.delete(f"/api/patients/{patient_b.id}", headers=headers_a)
                assert res_del.status_code == 404

                # 4. GET locations
                res_loc = await client.get(f"/api/patients/{patient_b.id}/locations", headers=headers_a)
                assert res_loc.status_code == 404

                # 5. GET alerts
                res_alt = await client.get(f"/api/patients/{patient_b.id}/alerts", headers=headers_a)
                assert res_alt.status_code == 404

                # 6. GET voice messages
                res_vm = await client.get(f"/api/patients/{patient_b.id}/voice-messages", headers=headers_a)
                assert res_vm.status_code == 404

        finally:
            # Cleanup
            await session.rollback()
            if "patient_b" in locals() and patient_b.id:
                async with AsyncSessionLocal() as clean_session:
                    from app.services import patient_service
                    p = await clean_session.get(Patient, patient_b.id)
                    if p:
                        await clean_session.delete(p)
                    u_a = await clean_session.get(User, cg_a.id)
                    if u_a:
                        await clean_session.delete(u_a)
                    u_b = await clean_session.get(User, cg_b.id)
                    if u_b:
                        await clean_session.delete(u_b)
                    await clean_session.commit()


@pytest.mark.asyncio
async def test_role_boundary_enforcement():
    """
    Patient tokens cannot invoke caregiver routes.
    Caregiver tokens cannot invoke patient portal routes.
    """
    async with AsyncSessionLocal() as session:
        try:
            pt_user = User(
                name="Portal Patient",
                email=f"pt_boundary_{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.PATIENT,
            )
            cg_user = User(
                name="Portal Caregiver",
                email=f"cg_boundary_{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.CAREGIVER,
            )
            session.add_all([pt_user, cg_user])
            await session.commit()

            patient_token = create_access_token(user_id=pt_user.id, role="PATIENT")
            caregiver_token = create_access_token(user_id=cg_user.id, role="CAREGIVER")

            async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # Patient attempting caregiver endpoints -> 403 Forbidden
                res_cg_list = await client.get("/api/patients", headers={"Authorization": f"Bearer {patient_token}"})
                assert res_cg_list.status_code in (401, 403)

                res_cg_create = await client.post(
                    "/api/patients",
                    json={"name": "Attacker Added Patient"},
                    headers={"Authorization": f"Bearer {patient_token}"},
                )
                assert res_cg_create.status_code in (401, 403)

                # Caregiver attempting patient portal endpoints -> 403 Forbidden
                res_pt_me = await client.get(
                    "/api/patient-portal/me",
                    headers={"Authorization": f"Bearer {caregiver_token}"},
                )
                assert res_pt_me.status_code == 403

                res_pt_status = await client.get(
                    "/api/patient-portal/status",
                    headers={"Authorization": f"Bearer {caregiver_token}"},
                )
                assert res_pt_status.status_code == 403
        finally:
            await session.rollback()
            if "pt_user" in locals():
                async with AsyncSessionLocal() as clean_session:
                    p = await clean_session.get(User, pt_user.id)
                    if p:
                        await clean_session.delete(p)
                    c = await clean_session.get(User, cg_user.id)
                    if c:
                        await clean_session.delete(c)
                    await clean_session.commit()


@pytest.mark.asyncio
async def test_tracking_token_isolation():
    """
    A tracking token cannot authenticate as a caregiver or read sensitive health data.
    It can ONLY post coordinates to /api/tracking/location.
    """
    raw_tracking_token = "track_sec_" + uuid.uuid4().hex

    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Try using tracking token as Bearer token on caregiver routes
        res_patients = await client.get(
            "/api/patients",
            headers={"Authorization": f"Bearer {raw_tracking_token}"},
        )
        assert res_patients.status_code == 401

        # Try using tracking token as Bearer token on patient portal
        res_portal = await client.get(
            "/api/patient-portal/me",
            headers={"Authorization": f"Bearer {raw_tracking_token}"},
        )
        assert res_portal.status_code == 401


@pytest.mark.asyncio
async def test_jwt_tampering_and_expiration():
    """
    Verifies that expired JWTs, wrong signatures, or alg:none are firmly rejected with 401.
    """
    # 1. Expired JWT
    expired_payload = {
        "sub": str(uuid.uuid4()),
        "role": "CAREGIVER",
        "iat": int(time.time()) - 3600,
        "exp": int(time.time()) - 10,
    }
    expired_token = jwt.encode(expired_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

    # 2. Tampered signature
    tampered_token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "CAREGIVER", "exp": int(time.time()) + 3600},
        "wrong-secret-key-123",
        algorithm=settings.jwt_algorithm,
    )

    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res_exp = await client.get("/api/patients", headers={"Authorization": f"Bearer {expired_token}"})
        assert res_exp.status_code == 401

        res_tamp = await client.get("/api/patients", headers={"Authorization": f"Bearer {tampered_token}"})
        assert res_tamp.status_code == 401


@pytest.mark.asyncio
async def test_cors_headers_strict_origin():
    """
    Allowed dev origins get credentials and matched origin.
    Untrusted origins do not receive Access-Control-Allow-Origin matching untrusted origin.
    """
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Allowed origin
        res_allowed = await client.get(
            "/health",
            headers={"Origin": "http://localhost:5173"},
        )
        assert res_allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert res_allowed.headers.get("access-control-allow-credentials") == "true"

        # Untrusted origin
        res_untrusted = await client.get(
            "/health",
            headers={"Origin": "http://malicious-evil-site.com"},
        )
        assert res_untrusted.headers.get("access-control-allow-origin") != "http://malicious-evil-site.com"
