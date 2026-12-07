"""
Authorization foundation: whether an authenticated user is allowed to
access a specific patient's data.

This is deliberately independent of any specific patient/location/
alert route — future endpoints for those resources (later phases)
depend on user_can_access_patient (directly, or via the FastAPI
wrapper in app/api/deps.py) rather than re-implementing this check.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.patient_caregiver import PatientCaregiver


async def user_can_access_patient(
    db: AsyncSession, user_id: uuid.UUID, patient_id: uuid.UUID
) -> bool:
    """
    True only if there is an active caregiver assignment linking this
    user to this patient. A valid JWT alone is never sufficient — the
    patient_id from a request is never trusted on its own; this always
    checks the current state of patient_caregivers in the database.
    """
    stmt = (
        select(PatientCaregiver.id)
        .where(
            PatientCaregiver.user_id == user_id,
            PatientCaregiver.patient_id == patient_id,
            PatientCaregiver.is_active.is_(True),
        )
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none() is not None


async def get_caregiver_patient_role(
    db: AsyncSession, user_id: uuid.UUID, patient_id: uuid.UUID
) -> str | None:
    """Returns 'OWNER' or 'VIEWER' if an active link exists, else None."""
    stmt = (
        select(PatientCaregiver.role)
        .where(
            PatientCaregiver.user_id == user_id,
            PatientCaregiver.patient_id == patient_id,
            PatientCaregiver.is_active.is_(True),
        )
        .limit(1)
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def user_is_patient_owner(
    db: AsyncSession, user_id: uuid.UUID, patient_id: uuid.UUID
) -> bool:
    role = await get_caregiver_patient_role(db, user_id, patient_id)
    return (role or "").upper() == "OWNER"
