"""
Caregiver-protected, read-only notification log retrieval. Entries are
only ever created as a side effect of alert generation
(app/services/notification_service.py, called from
risk_detection_service) — there is no endpoint to create one directly.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient
from app.core.config import settings
from app.db.session import get_db
from app.models.patient import Patient
from app.schemas.notification import NotificationLogListResponse, NotificationLogResponse
from app.services import notification_service

router = APIRouter(prefix="/api/patients/{patient_id}", tags=["notifications"])


@router.get("/notifications", response_model=NotificationLogListResponse)
async def list_notifications(
    limit: int = Query(
        default=settings.location_history_default_limit,
        ge=1,
        le=settings.location_history_max_limit,
    ),
    offset: int = Query(default=0, ge=0),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> NotificationLogListResponse:
    """Newest-first (created_at DESC); same bounded pagination
    convention as location history and alerts."""
    logs, has_more = await notification_service.list_notifications(db, patient.id, limit, offset)
    return NotificationLogListResponse(
        items=[NotificationLogResponse.model_validate(log) for log in logs],
        limit=limit,
        offset=offset,
        returned_count=len(logs),
        has_more=has_more,
    )
