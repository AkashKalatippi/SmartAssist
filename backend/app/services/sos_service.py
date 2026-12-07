"""
SOS event service.

Handles patient-initiated SOS: creation with cancel window, patient
self-cancellation, and caregiver resolution.

DISCLAIMER: This is a technical alert dispatch feature only. It does
NOT replace contacting emergency services (112/911). Caregivers must
independently decide whether to involve emergency services.

The system NEVER claims any notification was delivered unless a
configured provider confirmed it.
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.alert import AlertSeverity, AlertStatus
from app.models.sos_event import SOSEvent
from app.services import alert_service, notification_service


async def trigger_sos(
    db: AsyncSession,
    patient_id: uuid.UUID,
    latitude: float | None = None,
    longitude: float | None = None,
) -> SOSEvent:
    """
    Create a new SOS event. Sets cancel_deadline to now + SOS_CANCEL_WINDOW_SECONDS.
    Also creates a CRITICAL Alert and dispatches caregiver notifications.
    """
    now = datetime.now(timezone.utc)
    event = SOSEvent(
        id=uuid.uuid4(),
        patient_id=patient_id,
        status="active",
        latitude=latitude,
        longitude=longitude,
        triggered_at=now,
        cancel_deadline=now + timedelta(seconds=settings.sos_cancel_window_seconds),
    )
    db.add(event)

    # Create CRITICAL alert for caregivers
    alert = await alert_service.create_alert(
        db,
        patient_id=patient_id,
        alert_type="SOS",
        severity=AlertSeverity.CRITICAL,
        reason="Patient triggered SOS emergency assistance from patient portal.",
        latitude=latitude,
        longitude=longitude,
        occurred_at=now,
        related_risk_event=f"sos_event_id={event.id}",
    )
    await notification_service.notify_caregivers_of_alert(
        db, alert, message="CRITICAL: Patient triggered SOS emergency assistance!"
    )

    await db.commit()
    await db.refresh(event)
    return event


async def cancel_sos(
    db: AsyncSession,
    event: SOSEvent,
    reason: str = "Patient confirmed they are OK: cancelled SOS emergency.",
) -> SOSEvent:
    """
    Patient-side cancellation ("I'm OK - cancel SOS").
    Works both during initial window and after dispatch.
    Resolves active SOS alert, creates an informational SOS_CANCELLED alert,
    notifies caregivers, and commits to the DB.
    """
    now = datetime.now(timezone.utc)
    if event.status != "active":
        return event  # Already cancelled or resolved

    event.status = "cancelled"
    event.cancelled_at = now

    # Auto-resolve the active SOS alert if any
    active_alert = await alert_service.get_active_alert(db, event.patient_id, "SOS")
    if active_alert:
        active_alert.status = AlertStatus.RESOLVED

    # Record SOS_CANCELLED alert for audit logging
    cancel_alert = await alert_service.create_alert(
        db,
        patient_id=event.patient_id,
        alert_type="SOS_CANCELLED",
        severity=AlertSeverity.LOW,
        reason=reason,
        latitude=event.latitude,
        longitude=event.longitude,
        occurred_at=now,
        related_risk_event=f"sos_event_id={event.id}",
    )
    await notification_service.notify_caregivers_of_alert(
        db, cancel_alert, message="SOS cancelled: Patient confirmed they are OK."
    )

    await db.commit()
    await db.refresh(event)
    return event


async def resolve_sos(
    db: AsyncSession,
    event: SOSEvent,
) -> SOSEvent:
    """
    Caregiver-side resolution.
    """
    now = datetime.now(timezone.utc)
    event.status = "resolved"
    event.resolved_at = now

    # Resolve corresponding active SOS alert
    active_alert = await alert_service.get_active_alert(db, event.patient_id, "SOS")
    if active_alert:
        active_alert.status = AlertStatus.RESOLVED

    await db.commit()
    await db.refresh(event)
    return event


async def get_active_sos(
    db: AsyncSession,
    patient_id: uuid.UUID,
) -> SOSEvent | None:
    """Returns the current active SOS event for a patient, if any."""
    result = await db.execute(
        select(SOSEvent).where(
            SOSEvent.patient_id == patient_id,
            SOSEvent.status == "active",
        ).order_by(SOSEvent.triggered_at.desc()).limit(1)
    )
    return result.scalar_one_or_none()


async def list_sos_events(
    db: AsyncSession,
    patient_id: uuid.UUID,
    limit: int = 20,
) -> list[SOSEvent]:
    result = await db.execute(
        select(SOSEvent).where(SOSEvent.patient_id == patient_id)
        .order_by(SOSEvent.triggered_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())

