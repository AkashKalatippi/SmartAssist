from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient, get_current_user
from app.db.session import get_db
from app.models.patient import Patient, PatientStatus
from app.models.user import User
from app.schemas.patient import (
    PatientCreate,
    PatientCredentialsResponse,
    PatientDeleteResponse,
    PatientResponse,
    PatientStatusUpdate,
    PatientUpdate,
    PatientWithAccountCreate,
    ResetPatientPasswordRequest,
)
from app.schemas.tracking import (
    LatestLocationInfo,
    PatientTrackingStatusResponse,
    TrackingCredentialIssued,
    TrackingCredentialRevoked,
)
from app.services import patient_service, tracking_service

router = APIRouter(prefix="/api/patients", tags=["patients"])


@router.post("", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient(
    payload: PatientCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    return await patient_service.create_patient(db, current_user.id, payload)


@router.post(
    "/with-account",
    response_model=PatientCredentialsResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_patient_with_account(
    payload: PatientWithAccountCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PatientCredentialsResponse:
    return await patient_service.create_patient_with_account(db, current_user.id, payload)


@router.post("/{patient_id}/reset-password", response_model=PatientCredentialsResponse)
async def reset_patient_password(
    payload: ResetPatientPasswordRequest,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientCredentialsResponse:
    return await patient_service.reset_patient_password(db, patient, payload.new_password)


@router.get("", response_model=list[PatientResponse])
async def list_patients(
    status_filter: PatientStatus = Query(default=PatientStatus.ACTIVE, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PatientResponse]:
    return await patient_service.list_authorized_patients(
        db, current_user.id, status_filter, limit, offset
    )


@router.get("/{patient_id}", response_model=PatientResponse)
async def get_patient(patient: Patient = Depends(get_authorized_patient)) -> Patient:
    return patient


@router.patch("/{patient_id}", response_model=PatientResponse)
async def update_patient(
    payload: PatientUpdate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    return await patient_service.update_patient(db, patient, payload)


@router.patch("/{patient_id}/status", response_model=PatientResponse)
async def update_patient_status(
    payload: PatientStatusUpdate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    return await patient_service.update_patient_status(db, patient, payload.status)


@router.delete("/{patient_id}", response_model=PatientDeleteResponse)
async def delete_patient(
    patient: Patient = Depends(get_authorized_patient),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PatientDeleteResponse:
    """
    Caregiver deletion / unlinking:
    - If other active caregivers are assigned, unlinks the caller.
    - If caller is the last linked caregiver, permanently deletes the patient
      and cascades across all dependent locations, safe zones, alerts, etc.
    """
    result = await patient_service.delete_or_unlink_patient(db, current_user.id, patient)
    return PatientDeleteResponse(**result)


@router.post(
    "/{patient_id}/tracking",
    response_model=TrackingCredentialIssued,
    status_code=status.HTTP_201_CREATED,
)
async def create_tracking_credential(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> TrackingCredentialIssued:
    """
    Issues a new tracking credential for the patient's tracking page.
    The raw token in this response is the only time it is ever
    exposed — it is not retrievable again afterward, by this or any
    other endpoint.
    """
    credential, raw_token = await tracking_service.create_tracking_credential(db, patient.id)
    return TrackingCredentialIssued(
        tracking_token=raw_token,
        patient_id=patient.id,
        created_at=credential.created_at,
    )


@router.delete("/{patient_id}/tracking", response_model=TrackingCredentialRevoked)
async def revoke_tracking_credential(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> TrackingCredentialRevoked:
    """Stops future location submissions only — historical locations are untouched."""
    await tracking_service.revoke_tracking_credential(db, patient.id)
    return TrackingCredentialRevoked()


@router.get("/{patient_id}/location/latest", response_model=PatientTrackingStatusResponse)
async def get_latest_location(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> PatientTrackingStatusResponse:
    """
    Read-only. Location creation remains exclusively through
    POST /api/tracking/location using the patient's tracking
    credential — a caregiver can never write a location through this
    or any other caregiver-authenticated endpoint.

    Returns 200 with status=NEVER_REPORTED (not 404) when the patient
    has never submitted a location — see
    app/schemas/tracking.py::PatientTrackingStatusResponse for why.
    """
    location, status_value, last_seen_at, age_seconds = await tracking_service.get_tracking_status(
        db, patient.id
    )
    loc_info = LatestLocationInfo.model_validate(location) if location else None
    if loc_info and location:
        speed_kmh = float(location.speed) * 3.6 if location.speed is not None else 0.0
        from app.services.transport_service import classify_transport_mode
        loc_info.transport_mode = classify_transport_mode(speed_kmh)

    return PatientTrackingStatusResponse(
        patient_id=patient.id,
        status=status_value,
        latest_location=loc_info,
        last_seen_at=last_seen_at,
        location_age_seconds=age_seconds,
    )
