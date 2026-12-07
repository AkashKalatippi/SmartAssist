"""
Alert lifecycle: creation (with de-duplication), listing, and
caregiver-driven status transitions.

Alerts are only ever CREATED from app/services/risk_detection_service.py
— nothing in this module decides *when* an alert is warranted; it only
implements the create/list/update mechanics that service relies on.
"""

import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status as http_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.schemas.alert import is_allowed_alert_status_transition


ALIAS_MAP: dict[str, list[str]] = {
    "LEFT_SAFE_ZONE": ["LEFT_SAFE_ZONE", "GEOFENCE_EXIT"],
    "GEOFENCE_EXIT": ["LEFT_SAFE_ZONE", "GEOFENCE_EXIT"],
    "ABNORMAL_MOVEMENT": ["ABNORMAL_MOVEMENT", "ANOMALOUS_MOVEMENT"],
    "ANOMALOUS_MOVEMENT": ["ABNORMAL_MOVEMENT", "ANOMALOUS_MOVEMENT"],
}


async def get_active_alert(
    db: AsyncSession, patient_id: uuid.UUID, alert_type: str
) -> Alert | None:
    """
    An unresolved alert of this exact type or alias (ACTIVE or ACKNOWLEDGED)
    already exists for this patient. Used to suppress creating a
    duplicate: the same unchanged abnormal condition must not generate
    a new alert every time risk is re-evaluated (every poll tick) — a
    new one of this type is only created after the previous one has
    been RESOLVED.
    """
    types = ALIAS_MAP.get(alert_type, [alert_type])
    result = await db.execute(
        select(Alert).where(
            Alert.patient_id == patient_id,
            Alert.alert_type.in_(types),
            Alert.status.in_([AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED]),
        )
    )
    return result.scalars().first()


async def create_alert(
    db: AsyncSession,
    patient_id: uuid.UUID,
    alert_type: str,
    severity: AlertSeverity,
    reason: str,
    latitude: float | None = None,
    longitude: float | None = None,
    occurred_at: datetime | None = None,
    related_risk_event: str | None = None,
) -> Alert:
    """
    Adds and flushes (not commits) the new row — the caller
    (risk_detection_service) commits once, together with the
    notification log(s) created for the same alert, so the two are
    never left inconsistent by a crash between them.
    """
    if occurred_at is None:
        occurred_at = datetime.now(timezone.utc)

    alert = Alert(
        patient_id=patient_id,
        alert_type=alert_type,
        severity=severity,
        reason=reason,
        latitude=latitude,
        longitude=longitude,
        occurred_at=occurred_at,
        related_risk_event=related_risk_event,
        status=AlertStatus.ACTIVE,
    )
    db.add(alert)
    await db.flush()
    return alert


async def list_alerts(
    db: AsyncSession,
    patient_id: uuid.UUID,
    limit: int,
    offset: int,
    status_filter: AlertStatus | None,
) -> tuple[list[Alert], bool]:
    """Newest-first by occurred_at; same limit+1/has_more pagination
    pattern as location history — no separate COUNT query."""
    stmt = select(Alert).where(Alert.patient_id == patient_id)
    if status_filter is not None:
        stmt = stmt.where(Alert.status == status_filter)
    stmt = stmt.order_by(Alert.occurred_at.desc()).limit(limit + 1).offset(offset)

    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    has_more = len(rows) > limit
    return rows[:limit], has_more


async def update_alert_status(db: AsyncSession, alert: Alert, new_status: AlertStatus) -> Alert:
    if not is_allowed_alert_status_transition(alert.status, new_status):
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Cannot change alert status from {alert.status.value} to {new_status.value}.",
        )
    alert.status = new_status

    # Synchronize SOS event if alert is an SOS emergency
    if alert.alert_type == "SOS" and new_status == AlertStatus.RESOLVED:
        from app.models.sos_event import SOSEvent
        result = await db.execute(
            select(SOSEvent).where(
                SOSEvent.patient_id == alert.patient_id,
                SOSEvent.status == "active",
            )
        )
        for ev in result.scalars().all():
            ev.status = "resolved"
            ev.resolved_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(alert)
    return alert
