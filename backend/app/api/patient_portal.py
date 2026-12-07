"""
Patient portal endpoints: strictly scoped to the authenticated patient's own account.
Every endpoint here requires `require_patient` dependency which derives the patient
identity ONLY from the verified JWT sub claim (never client-supplied patient_id).
"""

from decimal import Decimal
import math
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_patient
from app.core.config import settings
from app.db.session import get_db
from app.models.emergency_contact import EmergencyContact
from app.models.location import Location
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.safe_zone import SafeZone
from app.models.user import User
from app.schemas.b7_features import CheckInResponse, CheckInRespond, LocationPingResponse
from app.services import b7_service
from app.models.voice_message import VoiceMessageSenderRole, VoiceMessageStatus
from app.schemas.geofence import GeofenceOverallStatus
from app.schemas.voice_message import (
    VoiceMessageListResponse,
    VoiceMessageResponse,
    VoiceMessagesReadRequest,
    VoiceMessagesReadResponse,
)
from app.services.geo import to_decimal
from app.services import (
    alert_service,
    geofence_service,
    notification_service,
    sse_service,
    tracking_service,
    voice_message_service,
)

router = APIRouter(prefix="/api/patient-portal", tags=["patient-portal"])


class PatientSafeZoneSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    radius_meters: float


class PatientEmergencyContactSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    contact_name: str
    phone: str
    relationship_to_patient: str | None = None


class PatientPortalMeResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    safe_zones: list[PatientSafeZoneSummary]
    emergency_contacts: list[PatientEmergencyContactSummary]
    caregivers: list[str]


class PatientPortalStatusResponse(BaseModel):
    geofence_status: str
    approaching_boundary: bool = False
    can_patient_pause_sharing: bool = True
    distance_to_zone_edge_meters: float | None
    distance_to_primary_zone_meters: float | None = None
    primary_zone_name: str | None
    primary_zone_latitude: float | None = None
    primary_zone_longitude: float | None = None
    primary_zone_radius_meters: float | None = None
    caretaker_phone: str | None = None
    outside_minutes: int = 0
    geofence_snoozed_until: datetime | None = None
    last_seen_at: datetime | None
    latitude: float | None
    longitude: float | None


class PatientLocationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy: float | None = Field(default=None, ge=0.0)
    altitude: float | None = None
    speed: float | None = Field(default=None, ge=0.0)
    heading: float | None = Field(default=None, ge=0.0, le=360.0)
    timestamp: datetime
    # Battery / device status (from Battery Status API; None = unavailable on device)
    battery_level: float | None = Field(default=None, ge=0.0, le=1.0)
    is_charging: bool | None = None
    is_heartbeat: bool = False

    @field_validator("latitude", "longitude")
    @classmethod
    def _finite_coords(cls, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Coordinates must be real, finite numbers.")
        return value

    @field_validator("timestamp")
    @classmethod
    def _timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("Timestamp must include explicit timezone information.")
        now = datetime.now(timezone.utc)
        if value > now:
            skew = (value - now).total_seconds()
            if skew > settings.location_max_future_skew_seconds:
                raise ValueError("Timestamp is too far in the future.")
        return value


@router.get("/me", response_model=PatientPortalMeResponse)
async def patient_me(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientPortalMeResponse:
    user, patient = patient_auth

    # Safe zones
    zones_res = await db.execute(
        select(SafeZone).where(SafeZone.patient_id == patient.id, SafeZone.is_active.is_(True))
    )
    zones = zones_res.scalars().all()

    # Emergency contacts
    contacts_res = await db.execute(
        select(EmergencyContact).where(
            EmergencyContact.patient_id == patient.id, EmergencyContact.is_active.is_(True)
        )
    )
    contacts = contacts_res.scalars().all()

    # Caregivers
    caregivers_res = await db.execute(
        select(User.name)
        .join(PatientCaregiver, PatientCaregiver.user_id == User.id)
        .where(PatientCaregiver.patient_id == patient.id, PatientCaregiver.is_active.is_(True))
    )
    caregiver_names = [row[0] for row in caregivers_res.all()]

    return PatientPortalMeResponse(
        id=patient.id,
        name=patient.name,
        email=user.email,
        safe_zones=[
            PatientSafeZoneSummary(
                id=z.id,
                name=z.name,
                latitude=float(z.latitude),
                longitude=float(z.longitude),
                radius_meters=float(z.radius_meters),
            )
            for z in zones
        ],
        emergency_contacts=[
            PatientEmergencyContactSummary(
                id=c.id,
                contact_name=c.contact_name,
                phone=c.phone,
                relationship_to_patient=c.relationship_to_patient,
            )
            for c in contacts
        ],
        caregivers=caregiver_names,
    )


@router.get("/status", response_model=PatientPortalStatusResponse)
async def patient_status(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientPortalStatusResponse:
    _user, patient = patient_auth

    overall_status, latest_loc, per_zone_results = await geofence_service.evaluate_geofence(
        db, patient.id
    )
    snapshot = geofence_service.build_geofence_snapshot(
        overall_status,
        per_zone_results,
        float(getattr(patient, "approaching_boundary_ratio", 0.85) or 0.85),
    )

    # Resolve primary caretaker / emergency contact phone for one-tap Call Caretaker
    caretaker_phone: str | None = None
    cg_phone_res = await db.execute(
        select(User.phone)
        .join(PatientCaregiver, PatientCaregiver.user_id == User.id)
        .where(
            PatientCaregiver.patient_id == patient.id,
            PatientCaregiver.is_active.is_(True),
            User.phone.is_not(None),
        )
        .order_by(PatientCaregiver.assigned_at.asc())
        .limit(1)
    )
    caretaker_phone = cg_phone_res.scalar_one_or_none()
    if not caretaker_phone:
        ec_res = await db.execute(
            select(EmergencyContact.phone)
            .where(
                EmergencyContact.patient_id == patient.id,
                EmergencyContact.is_active.is_(True),
            )
            .order_by(EmergencyContact.priority.asc())
            .limit(1)
        )
        caretaker_phone = ec_res.scalar_one_or_none()

    now_utc = datetime.now(timezone.utc)
    outside_since = getattr(patient, "geofence_outside_since", None)
    outside_minutes = (
        max(0, int((now_utc - outside_since).total_seconds() // 60))
        if outside_since and snapshot["geofence_status"] == GeofenceOverallStatus.OUTSIDE.value
        else 0
    )
    snoozed_until = getattr(patient, "geofence_snoozed_until", None)

    return PatientPortalStatusResponse(
        geofence_status=snapshot["geofence_status"],
        approaching_boundary=snapshot["approaching_boundary"],
        can_patient_pause_sharing=bool(getattr(patient, "can_patient_pause_sharing", True)),
        distance_to_zone_edge_meters=snapshot["distance_to_zone_edge_meters"],
        distance_to_primary_zone_meters=snapshot["distance_to_primary_zone_meters"],
        primary_zone_name=snapshot["primary_zone_name"],
        primary_zone_latitude=snapshot["primary_zone_latitude"],
        primary_zone_longitude=snapshot["primary_zone_longitude"],
        primary_zone_radius_meters=snapshot["primary_zone_radius_meters"],
        caretaker_phone=caretaker_phone,
        outside_minutes=outside_minutes,
        geofence_snoozed_until=snoozed_until if (snoozed_until and now_utc < snoozed_until) else None,
        last_seen_at=latest_loc.timestamp if latest_loc else None,
        latitude=float(latest_loc.latitude) if latest_loc else None,
        longitude=float(latest_loc.longitude) if latest_loc else None,
    )


@router.post("/location", status_code=status.HTTP_201_CREATED)
async def patient_submit_location(
    payload: PatientLocationSubmission,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _user, patient = patient_auth

    location = Location(
        patient_id=patient.id,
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
    await db.commit()

    # Event-driven geofence transition evaluation + live snapshot
    snapshot = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
        db, patient.id, location
    )

    # Battery alert evaluation
    from app.services.battery_service import evaluate_battery_alerts
    await evaluate_battery_alerts(db, patient.id, location)

    # Transport mode & overspeed evaluation
    from app.services.transport_service import evaluate_transport_alerts
    await evaluate_transport_alerts(db, patient.id, location)

    await sse_service.publish_patient_event(
        db,
        patient.id,
        "location_update",
        {
            "latitude": float(location.latitude),
            "longitude": float(location.longitude),
            "battery_level": payload.battery_level,
            "is_charging": payload.is_charging,
            **snapshot,
        },
    )

    return {"status": "success", **snapshot}


@router.post("/location/sharing-stopped")
async def patient_sharing_stopped(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Called when patient confirms pausing/stopping live location sharing."""
    _user, patient = patient_auth
    if not bool(getattr(patient, "can_patient_pause_sharing", True)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live location sharing cannot be paused per your caregiver's safety configuration.",
        )

    from app.models.alert import AlertSeverity

    alert = await alert_service.create_alert(
        db,
        patient_id=patient.id,
        alert_type="SHARING_STOPPED",
        severity=AlertSeverity.HIGH,
        reason="Patient paused or stopped live location sharing.",
        related_risk_event="event=SHARING_STOPPED",
    )
    await notification_service.notify_caregivers_of_alert(
        db, alert, f"ALERT: {patient.name} stopped live location sharing."
    )
    await db.commit()
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "sharing_stopped",
        {"alert_id": str(alert.id), "reason": alert.reason},
    )
    return {"status": "recorded", "alert_id": str(alert.id)}


class BatchLocationPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str | None = Field(default=None, max_length=64)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy: float | None = Field(default=None, ge=0.0)
    altitude: float | None = None
    speed: float | None = Field(default=None, ge=0.0)
    heading: float | None = Field(default=None, ge=0.0, le=360.0)
    timestamp: datetime
    battery_level: float | None = Field(default=None, ge=0.0, le=1.0)
    is_charging: bool | None = None
    is_heartbeat: bool = False

    @field_validator("latitude", "longitude")
    @classmethod
    def _finite_coords(cls, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Coordinates must be real, finite numbers.")
        return value

    @field_validator("timestamp")
    @classmethod
    def _timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("Timestamp must include explicit timezone information.")
        now = datetime.now(timezone.utc)
        if value > now:
            skew = (value - now).total_seconds()
            if skew > settings.location_max_future_skew_seconds:
                raise ValueError("Timestamp is too far in the future.")
        return value


class BatchLocationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    points: list[BatchLocationPoint] = Field(..., min_length=1, max_length=100)


@router.post("/location/batch", status_code=status.HTTP_201_CREATED)
async def patient_submit_location_batch(
    payload: BatchLocationSubmission,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Ingests a batch of offline/queued location observations.
    Validates points, enforces client_id idempotency, orders inserts chronologically,
    and triggers geofence/safety alerts ONLY on the newest valid point.
    """
    _user, patient = patient_auth

    # Collect client_ids to check for duplicates
    client_ids = [p.client_id for p in payload.points if p.client_id]
    existing_client_ids: set[str] = set()
    if client_ids:
        res = await db.execute(
            select(Location.client_id).where(
                Location.patient_id == patient.id,
                Location.client_id.in_(client_ids),
            )
        )
        existing_client_ids = {row[0] for row in res.all() if row[0]}

    points_to_insert: list[BatchLocationPoint] = []
    seen_in_batch: set[str] = set()
    for p in payload.points:
        if p.client_id:
            if p.client_id in existing_client_ids or p.client_id in seen_in_batch:
                continue
            seen_in_batch.add(p.client_id)
        points_to_insert.append(p)

    if not points_to_insert:
        return {
            "status": "success",
            "processed_count": 0,
            "ignored_count": len(payload.points),
            "message": "All points were duplicates.",
        }

    # Sort chronological ascending
    points_to_insert.sort(key=lambda x: x.timestamp)

    inserted_locations: list[Location] = []
    for p in points_to_insert:
        loc = Location(
            patient_id=patient.id,
            client_id=p.client_id,
            latitude=to_decimal(p.latitude),
            longitude=to_decimal(p.longitude),
            accuracy=to_decimal(p.accuracy),
            altitude=to_decimal(p.altitude),
            speed=to_decimal(p.speed),
            heading=to_decimal(p.heading),
            timestamp=p.timestamp,
            battery_level=to_decimal(p.battery_level),
            is_charging=p.is_charging,
            is_heartbeat=p.is_heartbeat,
        )
        db.add(loc)
        inserted_locations.append(loc)

    await db.commit()

    # Evaluates geofence/alerts only on the newest valid point (avoiding alert floods)
    newest_location = inserted_locations[-1]
    snapshot = await geofence_service.evaluate_and_handle_geofence_with_snapshot(
        db, patient.id, newest_location
    )

    from app.services.battery_service import evaluate_battery_alerts
    await evaluate_battery_alerts(db, patient.id, newest_location)

    from app.services.transport_service import evaluate_transport_alerts
    await evaluate_transport_alerts(db, patient.id, newest_location)

    await sse_service.publish_patient_event(
        db,
        patient.id,
        "location_update",
        {
            "latitude": float(newest_location.latitude),
            "longitude": float(newest_location.longitude),
            **snapshot,
        },
    )

    return {
        "status": "success",
        "processed_count": len(inserted_locations),
        "ignored_count": len(payload.points) - len(inserted_locations),
        **snapshot,
    }


# ── Medication Doses (Reminder tool only — NEVER medical or dosing advice) ──

from app.schemas.medication import DoseResponse


@router.get("/doses/today", response_model=list[DoseResponse])
async def get_today_doses(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> list[DoseResponse]:
    """
    Get all medication doses due for the patient today (local/UTC day).
    REMINDER TOOL ONLY: Not medical advice.
    """
    _user, patient = patient_auth
    now = datetime.now(timezone.utc)

    from app.services import medication_service
    from app.models.medication import Medication, MedicationDose, MedicationSchedule, DoseStatus

    # Materialize today's doses immediately
    await medication_service.materialize_doses_for_date(db, patient.id, now.date(), now_utc=now)

    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(hours=6)
    end_of_day = start_of_day + timedelta(hours=36)

    stmt = (
        select(MedicationDose, Medication.name, Medication.form, Medication.dosage_notes, Medication.instructions, MedicationSchedule.time_of_day)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.patient_id == patient.id,
            MedicationDose.due_at >= start_of_day,
            MedicationDose.due_at < end_of_day,
        )
        .order_by(MedicationDose.due_at.asc())
    )
    result = await db.execute(stmt)
    rows = result.all()

    doses = []
    for dose, med_name, form, dosage_notes, instructions, time_of_day in rows:
        doses.append(
            DoseResponse(
                id=dose.id,
                schedule_id=dose.schedule_id,
                patient_id=dose.patient_id,
                medication_name=med_name,
                form=form or "tablet",
                dosage_notes=dosage_notes,
                instructions=instructions,
                time_of_day=time_of_day,
                due_at=dose.due_at,
                status=dose.status,
                taken_at=dose.taken_at,
                snooze_count=dose.snooze_count,
                snoozed_until=dose.snoozed_until,
            )
        )
    return doses


class MedicationScheduleItem(BaseModel):
    dose_id: uuid.UUID
    medication_id: uuid.UUID
    medication_name: str
    form: str
    dosage_notes: str | None = None
    instructions: str | None = None
    scheduled_for: datetime
    status: str
    snooze_count: int
    max_snoozes: int
    response_window_minutes: int
    snooze_minutes: int


@router.get("/medications/schedule", response_model=list[MedicationScheduleItem])
async def get_medication_schedule(
    days: int = 7,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> list[MedicationScheduleItem]:
    """
    Returns upcoming medication dose schedule for the next `days` (default 7 days).
    Used by native mobile app to schedule exact local notifications and alarms.
    REMINDER TOOL ONLY: Never medical advice.
    """
    if days < 1 or days > 14:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Days must be between 1 and 14.",
        )

    _user, patient = patient_auth
    now = datetime.now(timezone.utc)

    from app.services import medication_service
    from app.models.medication import Medication, MedicationDose, MedicationSchedule

    # Materialize doses for each day in range
    for day_offset in range(days):
        target_date = (now + timedelta(days=day_offset)).date()
        await medication_service.materialize_doses_for_date(db, patient.id, target_date, now_utc=now)

    start_window = now - timedelta(hours=2)
    end_window = now + timedelta(days=days)

    stmt = (
        select(
            MedicationDose,
            Medication.id.label("med_id"),
            Medication.name.label("med_name"),
            Medication.form,
            Medication.dosage_notes,
            Medication.instructions,
            MedicationSchedule.time_of_day,
        )
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.patient_id == patient.id,
            MedicationDose.due_at >= start_window,
            MedicationDose.due_at <= end_window,
        )
        .order_by(MedicationDose.due_at.asc())
    )
    result = await db.execute(stmt)
    rows = result.all()

    items = []
    for dose, med_id, med_name, form, dosage_notes, instructions, time_of_day in rows:
        items.append(
            MedicationScheduleItem(
                dose_id=dose.id,
                medication_id=med_id,
                medication_name=med_name,
                form=form or "tablet",
                dosage_notes=dosage_notes,
                instructions=instructions,
                scheduled_for=dose.due_at,
                status=dose.status,
                snooze_count=dose.snooze_count,
                max_snoozes=settings.medication_max_snoozes,
                response_window_minutes=settings.medication_response_window_minutes,
                snooze_minutes=10,
            )
        )
    return items


class TakeDosePayload(BaseModel):
    taken_at: datetime | None = None


@router.post("/doses/{dose_id}/take", response_model=DoseResponse)
async def take_dose(
    dose_id: uuid.UUID,
    payload: TakeDosePayload | None = None,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> DoseResponse:
    """Mark a dose as taken. Idempotent if already marked taken; supports offline client-side taken_at."""
    _user, patient = patient_auth
    from app.models.medication import Medication, MedicationDose, MedicationSchedule, DoseStatus

    stmt = (
        select(MedicationDose, Medication.name, Medication.form, Medication.dosage_notes, Medication.instructions, MedicationSchedule.time_of_day)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.id == dose_id,
            MedicationDose.patient_id == patient.id,
        )
    )
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dose not found.")

    dose, med_name, form, dosage_notes, instructions, time_of_day = row

    # Idempotent return if already taken
    if dose.status == DoseStatus.TAKEN.value:
        return DoseResponse(
            id=dose.id,
            schedule_id=dose.schedule_id,
            patient_id=dose.patient_id,
            medication_name=med_name,
            form=form or "tablet",
            dosage_notes=dosage_notes,
            instructions=instructions,
            time_of_day=time_of_day,
            due_at=dose.due_at,
            status=dose.status,
            taken_at=dose.taken_at,
            snooze_count=dose.snooze_count,
            snoozed_until=dose.snoozed_until,
        )

    now = datetime.now(timezone.utc)
    target_taken_at = now

    if payload and payload.taken_at:
        # Validate client taken_at
        if payload.taken_at > now + timedelta(seconds=settings.location_max_future_skew_seconds):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="taken_at cannot be in the future.")
        target_taken_at = payload.taken_at

    dose.status = DoseStatus.TAKEN.value
    dose.taken_at = target_taken_at
    await db.commit()
    await db.refresh(dose)

    return DoseResponse(
        id=dose.id,
        schedule_id=dose.schedule_id,
        patient_id=dose.patient_id,
        medication_name=med_name,
        form=form or "tablet",
        dosage_notes=dosage_notes,
        instructions=instructions,
        time_of_day=time_of_day,
        due_at=dose.due_at,
        status=dose.status,
        taken_at=dose.taken_at,
        snooze_count=dose.snooze_count,
        snoozed_until=dose.snoozed_until,
    )


@router.post("/doses/{dose_id}/snooze", response_model=DoseResponse)
async def snooze_dose(
    dose_id: uuid.UUID,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> DoseResponse:
    """Snooze a dose."""
    _user, patient = patient_auth
    from app.models.medication import Medication, MedicationDose, MedicationSchedule, DoseStatus

    stmt = (
        select(MedicationDose, Medication, MedicationSchedule.time_of_day)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.id == dose_id,
            MedicationDose.patient_id == patient.id,
        )
    )
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dose not found.")

    dose, med, time_of_day = row
    now = datetime.now(timezone.utc)

    max_snoozes = med.max_snoozes or settings.medication_max_snoozes
    snooze_mins = med.snooze_duration_minutes or 10

    if dose.snooze_count >= max_snoozes:
        dose.status = DoseStatus.MISSED.value
    else:
        dose.status = DoseStatus.SNOOZED.value
        dose.snooze_count += 1
        dose.snoozed_until = now + timedelta(minutes=snooze_mins)

    await db.commit()
    await db.refresh(dose)

    return DoseResponse(
        id=dose.id,
        schedule_id=dose.schedule_id,
        patient_id=dose.patient_id,
        medication_name=med.name,
        form=med.form or "tablet",
        dosage_notes=med.dosage_notes,
        instructions=med.instructions,
        time_of_day=time_of_day,
        due_at=dose.due_at,
        status=dose.status,
        taken_at=dose.taken_at,
        snooze_count=dose.snooze_count,
        snoozed_until=dose.snoozed_until,
    )


@router.post("/doses/{dose_id}/skip", response_model=DoseResponse)
async def skip_dose(
    dose_id: uuid.UUID,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> DoseResponse:
    """Skip a dose."""
    _user, patient = patient_auth
    from app.models.medication import Medication, MedicationDose, MedicationSchedule, DoseStatus

    stmt = (
        select(MedicationDose, Medication, MedicationSchedule.time_of_day)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.id == dose_id,
            MedicationDose.patient_id == patient.id,
        )
    )
    result = await db.execute(stmt)
    row = result.first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dose not found.")

    dose, med, time_of_day = row
    dose.status = DoseStatus.SKIPPED.value
    await db.commit()
    await db.refresh(dose)

    return DoseResponse(
        id=dose.id,
        schedule_id=dose.schedule_id,
        patient_id=dose.patient_id,
        medication_name=med.name,
        form=med.form or "tablet",
        dosage_notes=med.dosage_notes,
        instructions=med.instructions,
        time_of_day=time_of_day,
        due_at=dose.due_at,
        status=dose.status,
        taken_at=dose.taken_at,
        snooze_count=dose.snooze_count,
        snoozed_until=dose.snoozed_until,
    )


# ── Voice Messages (Patient Portal) ──────────────────────────────────────────

@router.post("/voice-messages", response_model=VoiceMessageResponse)
async def patient_upload_voice_message(
    audio_file: UploadFile = File(...),
    duration_seconds: float = Form(0.0),
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessageResponse:
    """Patient records and uploads a voice note for their caretakers."""
    user, patient = patient_auth
    content = await audio_file.read()
    msg = await voice_message_service.save_patient_voice_message(
        db=db,
        patient_id=patient.id,
        audio_bytes=content,
        mime_type=audio_file.content_type or "audio/webm",
        duration_seconds=duration_seconds,
    )
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "voice_message",
        {
            "message_id": str(msg.id),
            "sender_role": "PATIENT",
            "sender_name": patient.name,
            "duration_seconds": msg.duration_seconds,
        },
    )
    return VoiceMessageResponse(
        id=msg.id,
        patient_id=msg.patient_id,
        sender_role=msg.sender_role,
        sender_user_id=None,
        sender_name="You",
        mime_type=msg.mime_type,
        duration_seconds=msg.duration_seconds,
        size_bytes=msg.size_bytes,
        text_content=msg.text_content,
        status=msg.status,
        created_at=msg.created_at,
        listened_at=msg.listened_at,
        audio_url=f"/api/patient-portal/voice-messages/{msg.id}/audio",
    )


@router.get("/voice-messages", response_model=VoiceMessageListResponse)
async def patient_list_voice_messages(
    limit: int = 50,
    before_id: uuid.UUID | None = None,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessageListResponse:
    """Retrieves conversation voice notes and caregiver replies newest-first."""
    user, patient = patient_auth
    messages, has_more, next_before_id, unread_count = (
        await voice_message_service.get_patient_conversation_messages(
            db,
            patient.id,
            limit=limit,
            before_id=before_id,
            viewer_role=VoiceMessageSenderRole.PATIENT,
        )
    )
    return await voice_message_service.serialize_voice_messages_response(
        db,
        messages,
        has_more,
        next_before_id,
        unread_count,
        patient_name=patient.name,
        patient_self_label="You",
        audio_prefix="/api/patient-portal/voice-messages",
    )


@router.get("/voice-messages/{message_id}/audio")
async def patient_get_voice_message_audio(
    message_id: uuid.UUID,
    range_header: str | None = Header(default=None, alias="Range"),
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Streams voice message audio for the patient with Range support."""
    user, patient = patient_auth
    msg = await voice_message_service.get_voice_message_by_id(db, message_id, patient.id)
    return voice_message_service.build_audio_range_response(msg, range_header)


@router.post("/voice-messages/{message_id}/listened", response_model=VoiceMessageResponse)
async def patient_mark_voice_message_listened(
    message_id: uuid.UUID,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessageResponse:
    """Patient marks a caregiver message as LISTENED."""
    user, patient = patient_auth
    msg = await voice_message_service.mark_message_as_listened(db, message_id, patient_id=patient.id)
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "voice_message",
        {"action": "listened", "message_id": str(msg.id)},
    )
    return VoiceMessageResponse(
        id=msg.id,
        patient_id=msg.patient_id,
        sender_role=msg.sender_role,
        sender_user_id=msg.sender_user_id,
        sender_name="Caregiver",
        mime_type=msg.mime_type,
        duration_seconds=msg.duration_seconds,
        size_bytes=msg.size_bytes,
        text_content=msg.text_content,
        status=msg.status,
        created_at=msg.created_at,
        listened_at=msg.listened_at,
        audio_url=f"/api/patient-portal/voice-messages/{msg.id}/audio" if msg.audio_data else None,
    )


@router.post("/voice-messages/read", response_model=VoiceMessagesReadResponse)
async def patient_mark_messages_read(
    payload: VoiceMessagesReadRequest | None = None,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessagesReadResponse:
    """Batch-marks incoming caregiver messages and matching notifications as read."""
    user, patient = patient_auth
    marked_ids, remaining_unread = await voice_message_service.mark_messages_read(
        db,
        patient_id=patient.id,
        reader_role=VoiceMessageSenderRole.PATIENT,
        viewer_user_id=user.id,
        message_ids=payload.message_ids if payload else None,
        up_to_id=payload.up_to_id if payload else None,
    )
    if marked_ids:
        await sse_service.publish_patient_event(
            db,
            patient.id,
            "voice_message",
            {"action": "read", "message_ids": [str(mid) for mid in marked_ids]},
        )
    return VoiceMessagesReadResponse(
        marked_count=len(marked_ids),
        message_ids=marked_ids,
        unread_count=remaining_unread,
    )


@router.post("/geofence/snooze")
async def patient_snooze_geofence_reminders(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """N1-C: Patient taps 'I know, going home' to snooze outside-zone reminders for 30 min."""
    from datetime import timedelta

    _user, patient = patient_auth
    now = datetime.now(timezone.utc)
    snooze_until = now + timedelta(minutes=30)
    patient.geofence_snoozed_until = snooze_until
    await db.commit()
    return {"snoozed_until": snooze_until.isoformat()}


@router.delete("/voice-messages/{message_id}")
async def patient_delete_voice_message(
    message_id: uuid.UUID,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Soft-deletes the patient's own voice message."""
    user, patient = patient_auth
    msg = await voice_message_service.soft_delete_voice_message(
        db,
        message_id=message_id,
        patient_id=patient.id,
        actor_user_id=user.id,
        actor_role=VoiceMessageSenderRole.PATIENT,
    )
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "voice_message",
        {"action": "deleted", "message_id": str(msg.id)},
    )
    return {"deleted": True, "message_id": str(msg.id)}


# ---------------------------------------------------------------------------
# B7 patient-portal extensions (check-ins, location pings)
# ---------------------------------------------------------------------------


@router.get("/check-ins/pending", response_model=CheckInResponse | None)
async def patient_get_pending_checkin(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> CheckInResponse | None:
    """Return the latest pending check-in for this patient, or null."""
    _user, patient = patient_auth
    checkin = await b7_service.get_latest_pending_checkin(db, patient.id)
    if checkin is None:
        return None
    return CheckInResponse(
        id=checkin.id,
        patient_id=checkin.patient_id,
        prompt_message=checkin.prompt_message,
        status=checkin.status,
        response_note=checkin.response_note,
        expires_at=checkin.expires_at,
        created_at=checkin.created_at,
        responded_at=checkin.responded_at,
    )


@router.post("/check-ins/{checkin_id}/respond", response_model=CheckInResponse)
async def patient_respond_checkin(
    checkin_id: uuid.UUID,
    body: CheckInRespond,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> CheckInResponse:
    """Patient responds to an Are-You-OK check-in."""
    _user, patient = patient_auth
    checkin = await b7_service.respond_to_checkin(
        db,
        checkin_id=checkin_id,
        patient=patient,
        response_status=body.status,
        note=body.note,
    )
    return CheckInResponse(
        id=checkin.id,
        patient_id=checkin.patient_id,
        prompt_message=checkin.prompt_message,
        status=checkin.status,
        response_note=checkin.response_note,
        expires_at=checkin.expires_at,
        created_at=checkin.created_at,
        responded_at=checkin.responded_at,
    )


@router.get("/location-pings/pending", response_model=LocationPingResponse | None)
async def patient_get_pending_ping(
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> LocationPingResponse | None:
    """Return the latest pending location ping, or null."""
    _user, patient = patient_auth
    ping = await b7_service.get_latest_pending_ping(db, patient.id)
    if ping is None:
        return None
    return LocationPingResponse(
        id=ping.id,
        patient_id=ping.patient_id,
        status=ping.status,
        created_at=ping.created_at,
        fulfilled_at=ping.fulfilled_at,
    )


@router.post("/location-pings/{ping_id}/fulfill")
async def patient_fulfill_ping(
    ping_id: uuid.UUID,
    patient_auth: tuple[User, Patient] = Depends(require_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Patient acknowledges location ping (actual location sent via POST /location)."""
    _user, patient = patient_auth
    count = await b7_service.fulfill_location_pings(db, patient.id, ping_id=ping_id)
    return {"fulfilled": count}
