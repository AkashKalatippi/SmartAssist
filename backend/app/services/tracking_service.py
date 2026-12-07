"""
Patient GPS tracking: issuing/revoking the secure tracking credential
a patient's tracking page uses instead of a caregiver JWT, and
recording locations submitted with a valid credential.

Authorization for the caregiver-facing operations (create/revoke) is
handled by the FastAPI dependencies in app/api/deps.py before these
functions run, exactly like patient_service — these functions assume
the caller is already authorized for the given patient_id.
"""

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.location import Location
from app.models.tracking_credential import TrackingCredential
from app.schemas.tracking import LocationSubmission, TrackingStatus
from app.services.geo import to_decimal
from app.services.security import generate_tracking_token, hash_tracking_token


async def create_tracking_credential(
    db: AsyncSession, patient_id: uuid.UUID
) -> tuple[TrackingCredential, str]:
    """
    Issues a new tracking credential, revoking any existing active one
    first (one active credential per patient — see
    docs/patient-tracking.md). The raw token is returned here, and
    only here; only its hash is ever stored.
    """
    await db.execute(
        update(TrackingCredential)
        .where(
            TrackingCredential.patient_id == patient_id,
            TrackingCredential.is_active.is_(True),
        )
        .values(is_active=False, revoked_at=datetime.now(timezone.utc))
    )

    raw_token = generate_tracking_token()
    credential = TrackingCredential(
        patient_id=patient_id,
        token_hash=hash_tracking_token(raw_token),
    )
    db.add(credential)
    await db.commit()
    await db.refresh(credential)
    return credential, raw_token


async def revoke_tracking_credential(db: AsyncSession, patient_id: uuid.UUID) -> None:
    """Revocation only stops future submissions — it never touches
    historical location records."""
    result = await db.execute(
        update(TrackingCredential)
        .where(
            TrackingCredential.patient_id == patient_id,
            TrackingCredential.is_active.is_(True),
        )
        .values(is_active=False, revoked_at=datetime.now(timezone.utc))
    )
    await db.commit()

    if result.rowcount == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active tracking credential for this patient.",
        )


async def submit_location(db: AsyncSession, payload: LocationSubmission) -> Location:
    """
    Resolves the patient purely from the tracking credential. The
    request never carries a patient_id, so there is nothing for a
    malicious client to spoof by supplying someone else's identifier.
    """
    token_hash = hash_tracking_token(payload.tracking_token)

    result = await db.execute(
        select(TrackingCredential).where(
            TrackingCredential.token_hash == token_hash,
            TrackingCredential.is_active.is_(True),
        )
    )
    credential = result.scalar_one_or_none()

    if credential is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked tracking credential.",
        )

    credential.last_used_at = datetime.now(timezone.utc)

    location = Location(
        patient_id=credential.patient_id,
        latitude=to_decimal(payload.latitude),
        longitude=to_decimal(payload.longitude),
        accuracy=to_decimal(payload.accuracy),
        altitude=to_decimal(payload.altitude),
        speed=to_decimal(payload.speed),
        heading=to_decimal(payload.heading),
        timestamp=payload.timestamp,
        battery_level=to_decimal(payload.battery_level),
        is_charging=payload.is_charging,
        is_heartbeat=payload.is_heartbeat,
    )
    db.add(location)

    try:
        await db.commit()
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not record location.",
        )

    # Event-driven geofence evaluation on location ingestion
    from app.services.geofence_service import evaluate_and_handle_geofence_with_snapshot
    snapshot = await evaluate_and_handle_geofence_with_snapshot(db, credential.patient_id, location)

    # Battery alert evaluation on ingestion
    from app.services.battery_service import evaluate_battery_alerts
    await evaluate_battery_alerts(db, credential.patient_id, location)

    # Transport mode & overspeed evaluation on ingestion
    from app.services.transport_service import evaluate_transport_alerts
    await evaluate_transport_alerts(db, credential.patient_id, location)

    from app.services.sse_service import publish_patient_event
    await publish_patient_event(
        db,
        credential.patient_id,
        "location_update",
        {
            "latitude": float(location.latitude),
            "longitude": float(location.longitude),
            **snapshot,
        },
    )

    return location


async def get_latest_location(db: AsyncSession, patient_id: uuid.UUID) -> Location | None:
    """
    Uses the existing (patient_id, timestamp) index from Phase 3 —
    ORDER BY timestamp DESC LIMIT 1 reads exactly one row, never the
    patient's full location history. Public (not just used by
    get_tracking_status below): app/services/geofence_service.py
    (Phase 9) reuses this exact query rather than duplicating it.
    """
    result = await db.execute(
        select(Location)
        .where(Location.patient_id == patient_id)
        .order_by(Location.timestamp.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def _compute_status(
    location: Location | None,
) -> tuple[TrackingStatus, datetime | None, float | None]:
    """
    Freshness is judged entirely from server-side UTC time — the
    frontend's clock is never trusted. A missing location is
    NEVER_REPORTED, never treated as an error or an emergency.
    """
    if location is None:
        return TrackingStatus.NEVER_REPORTED, None, None

    now = datetime.now(timezone.utc)
    age_seconds = (now - location.timestamp).total_seconds()
    if age_seconds <= settings.location_stale_after_seconds:
        return TrackingStatus.ACTIVE, location.timestamp, age_seconds
    return TrackingStatus.STALE, location.timestamp, age_seconds


async def get_tracking_status(
    db: AsyncSession, patient_id: uuid.UUID
) -> tuple[Location | None, TrackingStatus, datetime | None, float | None]:
    """One query, then a pure computation — no second database read
    needed to derive the status from what was already fetched."""
    location = await get_latest_location(db, patient_id)
    status_value, last_seen_at, age_seconds = _compute_status(location)
    return location, status_value, last_seen_at, age_seconds
