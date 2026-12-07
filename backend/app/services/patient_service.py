"""
Patient management business logic.

Authorization (whether the caller may act on a given patient) is
handled by the FastAPI dependencies in app/api/deps.py *before* these
functions are ever called for a specific existing patient — these
functions assume the caller is already authorized for any Patient
object they're given. The one exception is create_patient, where
there is no existing patient to authorize against yet; it establishes
authorization itself by creating the creator's assignment.
"""

import uuid

import secrets
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.alert import Alert
from app.models.b7_features import (
    Appointment,
    CaregiverInvitation,
    CheckIn,
    LiveShareLink,
    LocationPingRequest,
    PatientIdCard,
)
from app.models.device_token import DeviceToken
from app.models.emergency_contact import EmergencyContact
from app.models.location import Location
from app.models.medication import Medication, MedicationDose, MedicationSchedule
from app.models.ml_result import MLResult
from app.models.notification_log import NotificationLog
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.push_subscription import PushSubscription
from app.models.safe_zone import SafeZone
from app.models.sos_event import SOSEvent
from app.models.tracking_credential import TrackingCredential
from app.models.user import User, UserRole
from app.models.user_notification import UserNotification, UserPreference
from app.models.voice_message import VoiceMessage
from app.schemas.patient import (
    PatientCreate,
    PatientCredentialsResponse,
    PatientResponse,
    PatientUpdate,
    PatientWithAccountCreate,
)
from app.schemas.tracking import LatestLocationInfo
from app.services.auth_service import normalize_email
from app.services.geo import calculate_distance_meters
from app.services.security import hash_password
from app.services.tracking_service import _compute_status


async def create_patient(
    db: AsyncSession, creator_user_id: uuid.UUID, payload: PatientCreate
) -> Patient:
    """
    Creates the patient and the creator's caregiver assignment in one
    transaction: if the assignment insert fails for any reason, the
    patient creation is rolled back too, so a patient is never left
    orphaned without the one assignment that would let anyone reach it.
    """
    patient = Patient(
        name=payload.name,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        phone=payload.phone,
        address=payload.address,
        medical_notes=payload.medical_notes,
        photo_url=payload.photo_url,
        can_patient_pause_sharing=payload.can_patient_pause_sharing,
        approaching_boundary_ratio=payload.approaching_boundary_ratio,
    )
    db.add(patient)
    await db.flush()  # assigns patient.id without committing yet

    db.add(PatientCaregiver(user_id=creator_user_id, patient_id=patient.id))

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create patient.",
        )

    await db.refresh(patient)
    return patient


async def list_authorized_patients(
    db: AsyncSession,
    user_id: uuid.UUID,
    status_filter: PatientStatus,
    limit: int,
    offset: int,
) -> list[PatientResponse]:
    """
    Only patients the given user has an active caregiver assignment
    for, matching status_filter. In one efficient set of batch queries:
    1. Loads authorized patients (with pagination)
    2. Loads the single latest location for each patient using ROW_NUMBER() window function
    3. Loads active safe zones for these patients to calculate real-time geofence status
    Returns enriched PatientResponse objects including telemetry & status.
    """
    stmt = (
        select(Patient)
        .join(PatientCaregiver, PatientCaregiver.patient_id == Patient.id)
        .where(
            PatientCaregiver.user_id == user_id,
            PatientCaregiver.is_active.is_(True),
            Patient.status == status_filter,
        )
        .order_by(Patient.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    patients = list(result.scalars().all())
    if not patients:
        return []

    patient_ids = [p.id for p in patients]

    # 2. Batch fetch single latest location per patient via window function (no N+1)
    loc_subq = (
        select(
            Location,
            func.row_number()
            .over(
                partition_by=Location.patient_id,
                order_by=Location.timestamp.desc(),
            )
            .label("rn"),
        )
        .where(Location.patient_id.in_(patient_ids))
        .subquery()
    )
    loc_alias = aliased(Location, loc_subq)
    loc_stmt = select(loc_alias).where(loc_subq.c.rn == 1)
    loc_result = await db.execute(loc_stmt)
    latest_locs = {loc.patient_id: loc for loc in loc_result.scalars().all()}

    # 3. Batch fetch active safe zones
    sz_stmt = select(SafeZone).where(
        SafeZone.patient_id.in_(patient_ids),
        SafeZone.is_active.is_(True),
    )
    sz_result = await db.execute(sz_stmt)
    patient_safe_zones: dict[uuid.UUID, list[SafeZone]] = {pid: [] for pid in patient_ids}
    for sz in sz_result.scalars().all():
        patient_safe_zones[sz.patient_id].append(sz)

    # 4. Construct enriched PatientResponse models
    responses: list[PatientResponse] = []
    for p in patients:
        loc = latest_locs.get(p.id)
        status_val, last_seen, _ = _compute_status(loc)

        if loc is None:
            geofence_status = "NO_LOCATION"
        else:
            zones = patient_safe_zones.get(p.id, [])
            if not zones:
                geofence_status = "NO_SAFE_ZONE"
            else:
                p_lat = float(loc.latitude)
                p_lon = float(loc.longitude)
                any_inside = any(
                    calculate_distance_meters(
                        p_lat, p_lon, float(z.latitude), float(z.longitude)
                    )
                    <= float(z.radius_meters)
                    for z in zones
                )
                geofence_status = "INSIDE" if any_inside else "OUTSIDE"

        loc_info = LatestLocationInfo.model_validate(loc) if loc else None
        if loc_info and loc:
            speed_kmh = float(loc.speed) * 3.6 if loc.speed is not None else 0.0
            from app.services.transport_service import classify_transport_mode
            loc_info.transport_mode = classify_transport_mode(speed_kmh)
        battery_level = (
            float(loc.battery_level) if loc and loc.battery_level is not None else None
        )
        is_charging = loc.is_charging if loc else None

        responses.append(
            PatientResponse(
                id=p.id,
                name=p.name,
                date_of_birth=p.date_of_birth,
                gender=p.gender,
                phone=p.phone,
                address=p.address,
                medical_notes=p.medical_notes,
                photo_url=p.photo_url,
                status=p.status,
                is_demo=p.is_demo,
                user_id=p.user_id,
                can_patient_pause_sharing=p.can_patient_pause_sharing,
                approaching_boundary_ratio=p.approaching_boundary_ratio,
                created_at=p.created_at,
                updated_at=p.updated_at,
                latest_location=loc_info,
                tracking_status=status_val,
                geofence_status=geofence_status,
                last_seen_at=last_seen,
                battery_level=battery_level,
                is_charging=is_charging,
            )
        )
    return responses


async def update_patient(db: AsyncSession, patient: Patient, payload: PatientUpdate) -> Patient:
    """Applies only the fields actually present in the request (partial update)."""
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(patient, field, value)

    await db.commit()
    await db.refresh(patient)
    return patient


async def update_patient_status(
    db: AsyncSession, patient: Patient, new_status: PatientStatus
) -> Patient:
    """
    A soft, reversible operation — this only ever changes the status
    column. It never deletes the patient row, and it has no effect on
    locations/alerts/ml_results/notification_logs, which remain
    exactly as they were.
    """
    patient.status = new_status
    await db.commit()
    await db.refresh(patient)
    return patient


async def create_patient_with_account(
    db: AsyncSession,
    creator_user_id: uuid.UUID,
    payload: PatientWithAccountCreate,
) -> PatientCredentialsResponse:
    """
    Creates the patient, the patient login user account, the caregiver link,
    the primary safe zone, and (optional) emergency contact in ONE single transaction.
    Rolls back fully on any error.
    """
    email = normalize_email(payload.patient_email)

    # 1. Check email uniqueness (case-insensitive) across users
    existing_user = await db.execute(select(User).where(User.email == email))
    if existing_user.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    try:
        # 2. Create the patient User row with PATIENT role
        patient_user = User(
            name=payload.name,
            email=email,
            password_hash=hash_password(payload.password),
            phone=payload.phone,
            role=UserRole.PATIENT,
        )
        db.add(patient_user)
        await db.flush()

        # 3. Create the Patient row linked to the user
        patient = Patient(
            name=payload.name,
            date_of_birth=payload.date_of_birth,
            gender=payload.gender,
            phone=payload.phone,
            address=payload.address,
            medical_notes=payload.medical_notes,
            user_id=patient_user.id,
        )
        db.add(patient)
        await db.flush()

        # 4. Link caregiver to patient
        db.add(PatientCaregiver(user_id=creator_user_id, patient_id=patient.id))

        # 5. Create primary safe zone
        safe_zone = SafeZone(
            patient_id=patient.id,
            name=payload.stay_area_name,
            latitude=Decimal(str(payload.latitude)),
            longitude=Decimal(str(payload.longitude)),
            radius_meters=Decimal(str(payload.radius_meters)),
            is_active=True,
        )
        db.add(safe_zone)

        # 6. Optional emergency contact
        if payload.emergency_contact_name and payload.emergency_contact_phone:
            contact = EmergencyContact(
                patient_id=patient.id,
                contact_name=payload.emergency_contact_name,
                phone=payload.emergency_contact_phone,
                priority=1,
                is_active=True,
            )
            db.add(contact)

        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email or patient already exists.",
        )
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create patient account.",
        )

    await db.refresh(patient)

    return PatientCredentialsResponse(
        patient=PatientResponse.model_validate(patient),
        portal_url="/patient/login",
        email=email,
        password=payload.password,
    )


async def reset_patient_password(
    db: AsyncSession,
    patient: Patient,
    new_password: str | None = None,
) -> PatientCredentialsResponse:
    """
    Caregiver-authorized reset of a patient's password.
    Generates a secure password if not provided and returns it once.
    """
    if not patient.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This patient does not have a linked user account.",
        )

    user = await db.get(User, patient.user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked user account not found.",
        )

    chosen_password = new_password or secrets.token_urlsafe(12)
    user.password_hash = hash_password(chosen_password)

    await db.commit()
    await db.refresh(patient)

    return PatientCredentialsResponse(
        patient=PatientResponse.model_validate(patient),
        portal_url="/patient/login",
        email=user.email,
        password=chosen_password,
        message="Patient password has been reset. This password is shown only once.",
    )


async def delete_or_unlink_patient(
    db: AsyncSession, caregiver_id: uuid.UUID, patient: Patient
) -> dict:
    """
    Caregiver patient deletion / removal logic:
    - If other active caregivers are linked, only unlink the calling caregiver.
    - If the calling caregiver is the last linked caregiver, permanently delete
      the patient with cascade of all dependent rows and patient user account.
    """
    stmt = (
        select(func.count(PatientCaregiver.id))
        .where(
            PatientCaregiver.patient_id == patient.id,
            PatientCaregiver.user_id != caregiver_id,
            PatientCaregiver.is_active.is_(True),
        )
    )
    other_links_count = (await db.execute(stmt)).scalar_one()

    if other_links_count > 0:
        # Multiple caregivers linked: only remove the calling caregiver's link
        await db.execute(
            delete(PatientCaregiver).where(
                PatientCaregiver.patient_id == patient.id,
                PatientCaregiver.user_id == caregiver_id,
            )
        )
        await db.commit()
        return {
            "action": "unlinked",
            "message": "Patient removed from your list",
            "patient_id": patient.id,
        }

    # Calling caregiver is the last linked caregiver: permanent cascade delete
    patient_id = patient.id
    user_id = patient.user_id

    # 1. Dependent rows in reverse FK constraint order
    await db.execute(delete(UserNotification).where(UserNotification.patient_id == patient_id))
    await db.execute(delete(NotificationLog).where(NotificationLog.patient_id == patient_id))
    await db.execute(delete(Alert).where(Alert.patient_id == patient_id))
    await db.execute(delete(VoiceMessage).where(VoiceMessage.patient_id == patient_id))
    await db.execute(delete(Location).where(Location.patient_id == patient_id))
    await db.execute(delete(MLResult).where(MLResult.patient_id == patient_id))
    await db.execute(delete(MedicationDose).where(MedicationDose.patient_id == patient_id))
    await db.execute(delete(MedicationSchedule).where(MedicationSchedule.patient_id == patient_id))
    await db.execute(delete(Medication).where(Medication.patient_id == patient_id))
    await db.execute(delete(SOSEvent).where(SOSEvent.patient_id == patient_id))
    await db.execute(delete(SafeZone).where(SafeZone.patient_id == patient_id))
    await db.execute(delete(EmergencyContact).where(EmergencyContact.patient_id == patient_id))
    await db.execute(delete(TrackingCredential).where(TrackingCredential.patient_id == patient_id))
    await db.execute(delete(LiveShareLink).where(LiveShareLink.patient_id == patient_id))
    await db.execute(delete(LocationPingRequest).where(LocationPingRequest.patient_id == patient_id))
    await db.execute(delete(CheckIn).where(CheckIn.patient_id == patient_id))
    await db.execute(delete(PatientIdCard).where(PatientIdCard.patient_id == patient_id))
    await db.execute(delete(Appointment).where(Appointment.patient_id == patient_id))
    await db.execute(delete(CaregiverInvitation).where(CaregiverInvitation.patient_id == patient_id))
    await db.execute(delete(PatientCaregiver).where(PatientCaregiver.patient_id == patient_id))

    # 2. Patient record
    await db.delete(patient)

    # 3. Patient portal login user
    if user_id:
        await db.execute(delete(UserNotification).where(UserNotification.user_id == user_id))
        await db.execute(delete(UserPreference).where(UserPreference.user_id == user_id))
        await db.execute(delete(DeviceToken).where(DeviceToken.user_id == user_id))
        await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user_id))
        user = await db.get(User, user_id)
        if user:
            await db.delete(user)

    await db.commit()
    return {
        "action": "deleted",
        "message": "Patient permanently deleted",
        "patient_id": patient_id,
    }
