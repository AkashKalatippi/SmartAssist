"""
Safe-zone CRUD business logic. Authorization (whether the caller may
act on the given patient_id, and — for a specific zone — whether that
zone actually belongs to that patient) is handled by the FastAPI
dependencies in app/api/deps.py before these functions run.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.safe_zone import SafeZone
from app.schemas.safe_zone import SafeZoneCreate, SafeZoneUpdate
from app.services.geo import to_decimal

_COORDINATE_FIELDS = {"latitude", "longitude", "radius_meters"}


async def create_safe_zone(
    db: AsyncSession, patient_id: uuid.UUID, payload: SafeZoneCreate
) -> SafeZone:
    safe_zone = SafeZone(
        patient_id=patient_id,
        name=payload.name,
        latitude=to_decimal(payload.latitude),
        longitude=to_decimal(payload.longitude),
        radius_meters=to_decimal(payload.radius_meters),
    )
    db.add(safe_zone)
    await db.commit()
    await db.refresh(safe_zone)
    return safe_zone


async def list_safe_zones(
    db: AsyncSession, patient_id: uuid.UUID, include_inactive: bool = False
) -> list[SafeZone]:
    """Only this patient's zones, never anyone else's — never loaded
    then filtered in Python."""
    stmt = select(SafeZone).where(SafeZone.patient_id == patient_id)
    if not include_inactive:
        stmt = stmt.where(SafeZone.is_active.is_(True))
    stmt = stmt.order_by(SafeZone.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def update_safe_zone(
    db: AsyncSession, safe_zone: SafeZone, payload: SafeZoneUpdate
) -> SafeZone:
    """Applies only the fields actually present in the request (partial update)."""
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if field in _COORDINATE_FIELDS:
            value = to_decimal(value)
        setattr(safe_zone, field, value)

    await db.commit()
    await db.refresh(safe_zone)
    return safe_zone


async def deactivate_safe_zone(db: AsyncSession, safe_zone: SafeZone) -> SafeZone:
    """
    A soft operation only — matches the Patient-status pattern from
    Phase 5. Never deletes the row, and has no effect on any other
    table (locations, alerts, ml_results are all untouched).
    """
    safe_zone.is_active = False
    await db.commit()
    await db.refresh(safe_zone)
    return safe_zone
