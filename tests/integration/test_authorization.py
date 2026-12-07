"""
Verifies the reusable patient-access authorization check
(app/services/authorization.user_can_access_patient) against real
data: an assigned caregiver passes, an unassigned one does not. This
predates any patient API — it tests the service function directly,
the same pattern as tests/integration/test_schema.py. Rows created
here are always rolled back, never committed.
"""

import uuid

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.user import User, UserRole
from app.services.authorization import user_can_access_patient

REQUIRES_DB_MESSAGE = (
    "DATABASE_URL is not set in backend/.env. These tests require a "
    "real, migrated Neon database; they do not fake success."
)


async def test_assigned_caregiver_can_access_patient_unassigned_cannot():
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    async with AsyncSessionLocal() as session:
        try:
            assigned_user = User(
                name="Assigned Caregiver",
                email=f"authz-assigned-{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.CAREGIVER,
            )
            unassigned_user = User(
                name="Unassigned Caregiver",
                email=f"authz-unassigned-{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.CAREGIVER,
            )
            patient = Patient(name="Authz Test Patient")
            session.add_all([assigned_user, unassigned_user, patient])
            await session.flush()

            session.add(PatientCaregiver(user_id=assigned_user.id, patient_id=patient.id))
            await session.flush()

            assert await user_can_access_patient(session, assigned_user.id, patient.id) is True
            assert await user_can_access_patient(session, unassigned_user.id, patient.id) is False
        finally:
            await session.rollback()


async def test_inactive_assignment_does_not_grant_access():
    """A revoked (is_active=False) assignment must not grant access,
    even though the row still exists for historical/audit purposes."""
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    async with AsyncSessionLocal() as session:
        try:
            user = User(
                name="Revoked Caregiver",
                email=f"authz-revoked-{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.CAREGIVER,
            )
            patient = Patient(name="Authz Test Patient Revoked")
            session.add_all([user, patient])
            await session.flush()

            session.add(
                PatientCaregiver(user_id=user.id, patient_id=patient.id, is_active=False)
            )
            await session.flush()

            assert await user_can_access_patient(session, user.id, patient.id) is False
        finally:
            await session.rollback()


async def test_unrelated_patient_id_does_not_grant_access():
    """A caregiver's assignment to one patient must not accidentally
    grant access to a different, unrelated patient id."""
    assert settings.is_database_configured, REQUIRES_DB_MESSAGE

    async with AsyncSessionLocal() as session:
        try:
            user = User(
                name="Caregiver With One Patient",
                email=f"authz-scoped-{uuid.uuid4()}@example.com",
                password_hash="not-a-real-hash",
                role=UserRole.CAREGIVER,
            )
            assigned_patient = Patient(name="Assigned Patient")
            other_patient = Patient(name="Other Patient")
            session.add_all([user, assigned_patient, other_patient])
            await session.flush()

            session.add(PatientCaregiver(user_id=user.id, patient_id=assigned_patient.id))
            await session.flush()

            assert await user_can_access_patient(session, user.id, assigned_patient.id) is True
            assert await user_can_access_patient(session, user.id, other_patient.id) is False
        finally:
            await session.rollback()


# --- ROLE ISOLATION & PATIENT PORTAL RESTRICTIONS (F6) ---


async def test_caregiver_token_rejected_on_patient_portal_routes():
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from app.services.security import create_access_token
    from app.db.session import engine
    from sqlalchemy import text

    caregiver_id = uuid.uuid4()
    caregiver_email = f"caregiver-role-{uuid.uuid4()}@example.com"
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO users (id, name, email, password_hash, role, is_active) "
                "VALUES (:id, 'Caregiver Role User', :email, 'hash', 'CAREGIVER', true)"
            ),
            {"id": caregiver_id, "email": caregiver_email},
        )

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            caregiver_token = create_access_token(
                caregiver_id,
                UserRole.CAREGIVER.value,
            )
            headers = {"Authorization": f"Bearer {caregiver_token}"}

            # Caregiver trying to access patient portal
            resp = await client.get("/api/patient-portal/me", headers=headers)
            assert resp.status_code == 403
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": caregiver_id})


async def test_patient_token_rejected_on_caregiver_routes():
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from app.services.security import create_access_token
    from app.db.session import engine
    from sqlalchemy import text

    patient_user_id = uuid.uuid4()
    patient_email = f"patient-role-{uuid.uuid4()}@example.com"
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO users (id, name, email, password_hash, role, is_active) "
                "VALUES (:id, 'Patient Role User', :email, 'hash', 'PATIENT', true)"
            ),
            {"id": patient_user_id, "email": patient_email},
        )

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            patient_token = create_access_token(
                patient_user_id,
                UserRole.PATIENT.value,
            )
            headers = {"Authorization": f"Bearer {patient_token}"}

            # Patient token trying to access caregiver patient list
            resp = await client.get("/api/patients", headers=headers)
            assert resp.status_code == 403

            # Patient token trying to create patient
            resp_post = await client.post("/api/patients", json={"name": "Forbidden"}, headers=headers)
            assert resp_post.status_code == 403
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": patient_user_id})


