"""
Read-only historical GPS retrieval. The `locations` table (Phase 3)
is append-only and remains the single source of truth for both the
latest-location endpoint (Phase 7, app/services/tracking_service.py)
and this history endpoint — nothing here writes, edits, or deletes a
location row.
"""

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.location import Location


def _ensure_utc_aware(value: datetime | None, field_name: str) -> datetime | None:
    """
    Rejects a naive timestamp outright rather than guessing its
    timezone (e.g. silently treating it as UTC or local time) — the
    same rule Phase 6 applies to submitted GPS timestamps.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{field_name} must be timezone-aware.",
        )
    return value.astimezone(timezone.utc)


async def get_location_history(
    db: AsyncSession,
    patient_id: uuid.UUID,
    limit: int,
    offset: int,
    start_time: datetime | None,
    end_time: datetime | None,
) -> tuple[list[Location], bool]:
    """
    Returns (locations, has_more). Filters and orders entirely at the
    database level (patient_id + the existing (patient_id, timestamp)
    index from Phase 3, timestamp DESC, LIMIT/OFFSET) — never loads a
    patient's full history into Python to paginate/filter there.
    """
    start_time = _ensure_utc_aware(start_time, "start_time")
    end_time = _ensure_utc_aware(end_time, "end_time")

    if start_time is not None and end_time is not None and start_time > end_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="start_time must not be after end_time.",
        )

    stmt = select(Location).where(Location.patient_id == patient_id)
    if start_time is not None:
        stmt = stmt.where(Location.timestamp >= start_time)
    if end_time is not None:
        stmt = stmt.where(Location.timestamp <= end_time)

    # Fetch one extra row to determine has_more without a separate
    # (more expensive) COUNT query.
    stmt = stmt.order_by(Location.timestamp.desc()).limit(limit + 1).offset(offset)

    result = await db.execute(stmt)
    rows = list(result.scalars().all())

    has_more = len(rows) > limit
    return rows[:limit], has_more
