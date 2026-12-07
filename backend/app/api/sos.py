"""
SOS (emergency) API.

Patient portal endpoints (POST /api/patient-portal/sos, POST …/sos/cancel)
and caregiver endpoint (POST /api/patients/{id}/sos/resolve,
GET /api/patients/{id}/sos).

DISCLAIMER: This system is a technical alert dispatch tool. It does NOT
replace contacting emergency services (112/911). Caregivers must independently
decide whether to involve emergency services. The system never claims a
notification was delivered unless a configured provider confirmed it.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient, require_patient
from app.db.session import get_db
from app.models.patient import Patient
from app.models.sos_event import SOSEvent
from app.services import sos_service, sse_service

caregiver_router = APIRouter(prefix="/api/patients/{patient_id}", tags=["sos"])
patient_router = APIRouter(prefix="/api/patient-portal/sos", tags=["sos-patient"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class SOSTriggerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float | None = None
    longitude: float | None = None


class SOSEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    patient_id: uuid.UUID
    status: str
    latitude: float | None
    longitude: float | None
    triggered_at: datetime
    cancelled_at: datetime | None
    resolved_at: datetime | None
    cancel_deadline: datetime | None
    created_at: datetime


# ── Caregiver-facing ──────────────────────────────────────────────────────────

@caregiver_router.get("/sos", response_model=list[SOSEventResponse])
async def list_sos_events(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[SOSEvent]:
    return await sos_service.list_sos_events(db, patient.id)


@caregiver_router.post("/sos/{sos_id}/resolve", response_model=SOSEventResponse)
async def resolve_sos(
    sos_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> SOSEvent:
    from sqlalchemy import select
    from app.models.sos_event import SOSEvent as _SOSEvent
    result = await db.execute(
        select(_SOSEvent).where(
            _SOSEvent.id == sos_id,
            _SOSEvent.patient_id == patient.id,
        )
    )
    event = result.scalar_one_or_none()
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SOS event not found.")
    if event.status != "active":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"SOS event is already '{event.status}'.",
        )
    resolved = await sos_service.resolve_sos(db, event)
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "sos",
        {"sos_id": str(resolved.id), "status": "resolved"},
    )
    return resolved


# ── Patient-portal-facing ─────────────────────────────────────────────────────

@patient_router.get("/active", response_model=SOSEventResponse | None)
async def get_active_sos(
    patient_ctx: tuple = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> SOSEvent | None:
    """Fetch currently active SOS event for this patient, if any."""
    _user, patient = patient_ctx
    return await sos_service.get_active_sos(db, patient.id)


@patient_router.post("", response_model=SOSEventResponse, status_code=status.HTTP_201_CREATED)
async def trigger_sos(
    payload: SOSTriggerRequest,
    patient_ctx: tuple = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> SOSEvent:
    """
    Patient triggers SOS. A cancel window opens for SOS_CANCEL_WINDOW_SECONDS.
    Caregivers receive a CRITICAL alert after the window expires.

    DISCLAIMER: Does not contact emergency services. Caregivers must
    independently decide whether to involve emergency services (112/911).
    """
    _user, patient = patient_ctx
    # Check for already-active SOS
    existing = await sos_service.get_active_sos(db, patient.id)
    if existing is not None:
        return existing
    created = await sos_service.trigger_sos(db, patient.id, payload.latitude, payload.longitude)
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "sos",
        {"sos_id": str(created.id), "status": "active"},
    )
    return created


@patient_router.post("/cancel", response_model=SOSEventResponse)
async def cancel_sos(
    patient_ctx: tuple = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> SOSEvent:
    """
    Cancel the active SOS ('I'm OK - cancel SOS').
    Works during countdown and after dispatch. Resolves active alerts and commits.
    """
    _user, patient = patient_ctx
    event = await sos_service.get_active_sos(db, patient.id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active SOS event.")
    cancelled = await sos_service.cancel_sos(db, event)
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "sos",
        {"sos_id": str(cancelled.id), "status": "cancelled"},
    )
    return cancelled
