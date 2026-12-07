"""
Caregiver-protected medication management API.

DISCLAIMER: This API manages TECHNICAL REMINDERS ONLY — never medical advice,
diagnostic evaluations, or dosing guidance. The system never interprets dosage_notes;
it stores them verbatim.
"""

from datetime import datetime, timedelta, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient
from app.core.config import settings
from app.db.session import get_db
from app.models.medication import Medication, MedicationDose, MedicationSchedule
from app.models.patient import Patient
from app.schemas.medication import (
    AdherenceSummaryResponse,
    DoseResponse,
    MedicationCreate,
    MedicationResponse,
    MedicationUpdate,
    ScheduleCreate,
    ScheduleResponse,
    TimelineDoseItem,
)
from app.services import medication_service, scheduler_service

router = APIRouter(prefix="/api/patients/{patient_id}/medications", tags=["medications"])


class ExtendMedicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extra_days: int = Field(ge=1, le=365)


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("", response_model=list[MedicationResponse])
async def list_medications(
    active_only: bool = False,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[Medication]:
    return await medication_service.list_medications(db, patient.id, active_only=active_only)


@router.post("", response_model=MedicationResponse, status_code=status.HTTP_201_CREATED)
async def create_medication(
    payload: MedicationCreate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Medication:
    return await medication_service.create_medication(
        db=db,
        patient_id=patient.id,
        name=payload.name,
        form=payload.form,
        dosage_notes=payload.dosage_notes,
        instructions=payload.instructions,
        reminder_times=payload.reminder_times,
        days_of_week=payload.days_of_week,
        start_date=payload.start_date,
        end_date=payload.end_date,
        duration_days=payload.duration_days,
        timezone_str=payload.timezone,
        reminder_window_minutes=payload.reminder_window_minutes,
        max_snoozes=payload.max_snoozes,
        snooze_duration_minutes=payload.snooze_duration_minutes,
    )


@router.patch("/{medication_id}", response_model=MedicationResponse)
async def update_medication(
    medication_id: uuid.UUID,
    payload: MedicationUpdate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Medication:
    med = await medication_service.get_medication(db, medication_id, patient.id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found.")
    return await medication_service.update_medication(
        db,
        med,
        name=payload.name,
        form=payload.form,
        dosage_notes=payload.dosage_notes,
        instructions=payload.instructions,
        reminder_times=payload.reminder_times,
        days_of_week=payload.days_of_week,
        start_date=payload.start_date,
        end_date=payload.end_date,
        duration_days=payload.duration_days,
        timezone_str=payload.timezone,
        reminder_window_minutes=payload.reminder_window_minutes,
        max_snoozes=payload.max_snoozes,
        snooze_duration_minutes=payload.snooze_duration_minutes,
        status=payload.status,
        is_active=payload.is_active,
    )


@router.post("/{medication_id}/pause", response_model=MedicationResponse)
async def pause_medication(
    medication_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Medication:
    med = await medication_service.get_medication(db, medication_id, patient.id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found.")
    return await medication_service.pause_medication(db, med)


@router.post("/{medication_id}/resume", response_model=MedicationResponse)
async def resume_medication(
    medication_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Medication:
    med = await medication_service.get_medication(db, medication_id, patient.id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found.")
    return await medication_service.resume_medication(db, med)


@router.post("/{medication_id}/extend", response_model=MedicationResponse)
async def extend_medication(
    medication_id: uuid.UUID,
    payload: ExtendMedicationRequest,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Medication:
    med = await medication_service.get_medication(db, medication_id, patient.id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found.")
    return await medication_service.extend_medication(db, med, payload.extra_days)


@router.delete("/{medication_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_medication(
    medication_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> None:
    med = await medication_service.get_medication(db, medication_id, patient.id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found.")
    await medication_service.delete_medication(db, med)


@router.get("/timeline/today", response_model=list[TimelineDoseItem])
async def get_today_timeline(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await medication_service.get_today_timeline(db, patient.id)


@router.get("/timeline/upcoming", response_model=list[TimelineDoseItem])
async def get_upcoming_7_days(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await medication_service.get_upcoming_7_days(db, patient.id)


@router.get("/{medication_id}/schedules", response_model=list[ScheduleResponse])
async def list_schedules(
    medication_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[MedicationSchedule]:
    med = await medication_service.get_medication(db, medication_id, patient.id)
    if med is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medication not found.")
    return [s for s in med.schedules if s.is_active]


@router.get("/adherence/summary", response_model=AdherenceSummaryResponse)
@router.get("/{medication_id}/adherence", response_model=AdherenceSummaryResponse)
async def get_adherence(
    medication_id: str | None = None,
    days: int = Query(default=7, ge=1, le=90),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> AdherenceSummaryResponse:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    summary = await medication_service.get_adherence_summary(db, patient.id, since)
    return AdherenceSummaryResponse(**summary)


# ── Dev-only test helper endpoint ─────────────────────────────────────────────

@router.post("/dev-test-dose", response_model=DoseResponse)
async def dev_create_test_dose(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> DoseResponse:
    """Dev-only: generates a test dose due in 1 minute to test sounds and alarms."""
    if settings.environment != "development":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dev test doses are only permitted when ENVIRONMENT=development.",
        )
    dose = await scheduler_service.create_dev_test_dose_in_one_minute(db, patient.id)
    return DoseResponse(
        id=dose.id,
        schedule_id=dose.schedule_id,
        patient_id=dose.patient_id,
        medication_name="[DEV] Test Alarm Dose",
        form="tablet",
        dosage_notes="1 test pill with water",
        instructions="Testing sound & alarm overlay",
        time_of_day=dose.due_at.strftime("%H:%M"),
        due_at=dose.due_at,
        status=dose.status,
        taken_at=dose.taken_at,
        snooze_count=dose.snooze_count,
        snoozed_until=dose.snoozed_until,
    )
