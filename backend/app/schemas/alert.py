import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.alert import AlertSeverity, AlertStatus

# Caregiver-facing transitions only. ACTIVE is never accepted here — it
# is set exclusively by the system (risk_detection_service) when an
# alert is first created; a caregiver can only move an alert forward
# (acknowledge it, or resolve it), never re-open a resolved one or
# re-declare it active themselves.
_ALLOWED_STATUS_TRANSITIONS: dict[AlertStatus, set[AlertStatus]] = {
    AlertStatus.ACTIVE: {AlertStatus.ACKNOWLEDGED, AlertStatus.RESOLVED},
    AlertStatus.ACKNOWLEDGED: {AlertStatus.RESOLVED},
    AlertStatus.RESOLVED: set(),
}


def is_allowed_alert_status_transition(current: AlertStatus, requested: AlertStatus) -> bool:
    return requested in _ALLOWED_STATUS_TRANSITIONS.get(current, set())


class AlertResponse(BaseModel):
    """
    Safe, explicit alert representation. Fields are listed by hand so
    the ORM's `patient`/`notification_logs` relationships never leak
    into this response.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    alert_type: str
    severity: AlertSeverity
    reason: str | None
    latitude: float | None
    longitude: float | None
    occurred_at: datetime
    related_risk_event: str | None
    status: AlertStatus
    created_at: datetime
    updated_at: datetime


class AlertListResponse(BaseModel):
    items: list[AlertResponse]
    limit: int
    offset: int
    returned_count: int
    has_more: bool


class AlertStatusUpdate(BaseModel):
    """
    The only alert field a caregiver may ever change directly. Every
    other field (type, severity, reason, coordinates, timestamps) is
    system-generated and immutable via the API.
    """

    model_config = ConfigDict(extra="forbid")

    status: AlertStatus
