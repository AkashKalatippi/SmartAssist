"""
Caregiver-protected alert retrieval and status transitions. Alerts
are only ever CREATED by the risk detection engine
(app/services/risk_detection_service.py) — this router never creates
one; it only lists them and lets a caregiver acknowledge/resolve.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_alert, get_authorized_patient
from app.core.config import settings
from app.db.session import get_db
from app.models.alert import Alert, AlertStatus
from app.models.patient import Patient
from app.schemas.alert import AlertListResponse, AlertResponse, AlertStatusUpdate
from app.services import alert_service

router = APIRouter(prefix="/api/patients/{patient_id}", tags=["alerts"])


@router.get("/alerts", response_model=AlertListResponse)
async def list_alerts(
    limit: int = Query(
        default=settings.location_history_default_limit,
        ge=1,
        le=settings.location_history_max_limit,
    ),
    offset: int = Query(default=0, ge=0),
    status: AlertStatus | None = Query(default=None),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> AlertListResponse:
    """Newest-first (occurred_at DESC); same bounded pagination
    convention as location history (Phase 10)."""
    alerts, has_more = await alert_service.list_alerts(db, patient.id, limit, offset, status)
    return AlertListResponse(
        items=[AlertResponse.model_validate(alert) for alert in alerts],
        limit=limit,
        offset=offset,
        returned_count=len(alerts),
        has_more=has_more,
    )


@router.patch("/alerts/{alert_id}", response_model=AlertResponse)
async def update_alert_status(
    payload: AlertStatusUpdate,
    alert: Alert = Depends(get_authorized_alert),
    db: AsyncSession = Depends(get_db),
) -> Alert:
    """
    The only mutation this API allows on an alert. Only forward
    transitions are accepted (ACTIVE -> ACKNOWLEDGED/RESOLVED,
    ACKNOWLEDGED -> RESOLVED) — see
    app/schemas/alert.is_allowed_alert_status_transition; anything else
    is rejected with 422.
    """
    return await alert_service.update_alert_status(db, alert, payload.status)
