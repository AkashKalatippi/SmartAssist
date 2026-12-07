"""
Reusable FastAPI dependencies for authentication and authorization.
Route modules depend on these rather than re-implementing token
parsing or access checks.
"""

import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.alert import Alert
from app.models.patient import Patient
from app.models.safe_zone import SafeZone
from app.models.user import User, UserRole
from app.services.authorization import get_caregiver_patient_role, user_can_access_patient
from app.services.security import decode_access_token

# auto_error=False so a missing Authorization header is handled below
# and always reported the same way (401) as an invalid/expired token,
# instead of FastAPI's built-in HTTPBearer default of a 403 for a
# missing header — keeping "who are you" failures consistently 401.
_bearer_scheme = HTTPBearer(auto_error=False)

_AUTH_ERROR = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated.",
    headers={"WWW-Authenticate": "Bearer"},
)

_FORBIDDEN_ROLE_ERROR = HTTPException(
    status_code=status.HTTP_403_FORBIDDEN,
    detail="Access denied for this account role.",
)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Resolve the caller's identity from a Bearer JWT and load the
    corresponding user from the database. Enforces that this user is a
    CAREGIVER or ADMIN (never a PATIENT role).
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _AUTH_ERROR

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise _AUTH_ERROR

    raw_user_id = payload.get("sub")
    try:
        user_id = uuid.UUID(str(raw_user_id))
    except (TypeError, ValueError):
        raise _AUTH_ERROR

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise _AUTH_ERROR

    # Role check: Caregiver routes reject PATIENT role tokens
    if user.role == UserRole.PATIENT:
        raise _FORBIDDEN_ROLE_ERROR

    return user


async def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> tuple[User, str]:
    """
    N4 Admin Dependency: enforces UserRole.ADMIN, separate audience ('smartassist-admin'),
    and non-revoked AdminSession jti. Returns (admin_user, jti).
    """
    from app.models.audit_log import AdminSession

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _AUTH_ERROR

    try:
        payload = decode_access_token(credentials.credentials, expected_audience="smartassist-admin")
    except jwt.PyJWTError:
        raise _AUTH_ERROR

    raw_user_id = payload.get("sub")
    jti = payload.get("jti")
    if not jti:
        raise _AUTH_ERROR

    try:
        user_id = uuid.UUID(str(raw_user_id))
    except (TypeError, ValueError):
        raise _AUTH_ERROR

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise _AUTH_ERROR
    if user.role != UserRole.ADMIN:
        raise _FORBIDDEN_ROLE_ERROR

    sess = (
        await db.execute(
            select(AdminSession).where(
                AdminSession.jti == jti,
                AdminSession.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if sess is None or sess.revoked_at is not None:
        raise _AUTH_ERROR

    return user, str(jti)


async def require_patient(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> tuple[User, Patient]:
    """
    Dependency for patient portal endpoints: resolves user identity from
    Bearer JWT, verifies role is PATIENT, and loads the linked Patient row.
    Derives the patient id ONLY from the JWT / linked patient row.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _AUTH_ERROR

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise _AUTH_ERROR

    raw_user_id = payload.get("sub")
    try:
        user_id = uuid.UUID(str(raw_user_id))
    except (TypeError, ValueError):
        raise _AUTH_ERROR

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise _AUTH_ERROR

    if user.role != UserRole.PATIENT:
        raise _FORBIDDEN_ROLE_ERROR

    patient_res = await db.execute(select(Patient).where(Patient.user_id == user.id))
    patient = patient_res.scalar_one_or_none()
    if patient is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No patient profile linked to this user.",
        )

    return user, patient


async def get_any_authenticated_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Resolve caller identity from Bearer JWT for any active user role
    (CAREGIVER, ADMIN, or PATIENT).
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _AUTH_ERROR

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise _AUTH_ERROR

    raw_user_id = payload.get("sub")
    try:
        user_id = uuid.UUID(str(raw_user_id))
    except (TypeError, ValueError):
        raise _AUTH_ERROR

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise _AUTH_ERROR

    return user


# Same response for "this patient doesn't exist" and "you have no
# assignment to this patient" — deliberately not distinguishable, so
# an unauthorized caller can never use the response to learn whether
# a given patient_id is even valid. Applies to every endpoint scoped
# by patient_id, not just the Patient resource's own CRUD.
_PATIENT_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND,
    detail="Patient not found.",
)


async def require_patient_access(
    patient_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    For future patient/location/geofence/alert/history endpoints that
    declare a `patient_id` path parameter and only need to keep using
    the caller's own identity (not the patient row itself). FastAPI
    supplies the same path value here automatically. A valid JWT is
    not enough — the user must also have an active assignment to this
    specific patient (see app/services/authorization.py).
    """
    if not await user_can_access_patient(db, current_user.id, patient_id):
        raise _PATIENT_NOT_FOUND
    return current_user


async def get_authorized_patient(
    patient_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    """
    For endpoints that need the patient row itself (e.g. GET/PATCH
    /api/patients/{patient_id}). Checks existence and authorization
    together and responds identically either way — see
    _PATIENT_NOT_FOUND.
    """
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise _PATIENT_NOT_FOUND
    if not await user_can_access_patient(db, current_user.id, patient_id):
        raise _PATIENT_NOT_FOUND
    return patient


require_caregiver_access = get_authorized_patient


async def require_caregiver_owner(
    patient_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Patient:
    """Enforces that caller has an active OWNER caregiver link to this patient (403 for VIEWER)."""
    patient = await db.get(Patient, patient_id)
    if patient is None:
        raise _PATIENT_NOT_FOUND
    role = await get_caregiver_patient_role(db, current_user.id, patient_id)
    if role is None:
        raise _PATIENT_NOT_FOUND
    if role.upper() != "OWNER":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewer caregivers have read-only access and cannot modify this patient.",
        )
    return patient


# Same enumeration-safe pattern as _PATIENT_NOT_FOUND: whether the
# safe_zone_id doesn't exist at all, or exists but belongs to a
# different patient, the caller sees the identical response either
# way.
_SAFE_ZONE_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND,
    detail="Safe zone not found.",
)


async def get_authorized_safe_zone(
    safe_zone_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> SafeZone:
    """
    For endpoints scoped to one specific safe zone
    (GET/PATCH/DELETE .../safe-zones/{safe_zone_id}). Patient
    authorization is already enforced by get_authorized_patient above;
    this additionally confirms the requested safe_zone_id actually
    belongs to that same patient — a caregiver assigned to Patient A
    must not be able to reach Patient B's safe zone just by knowing
    its id and pairing it with Patient A's patient_id in the URL.
    """
    safe_zone = await db.get(SafeZone, safe_zone_id)
    if safe_zone is None or safe_zone.patient_id != patient.id:
        raise _SAFE_ZONE_NOT_FOUND
    return safe_zone


# Same enumeration-safe pattern as _SAFE_ZONE_NOT_FOUND.
_ALERT_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND,
    detail="Alert not found.",
)


async def get_authorized_alert(
    alert_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> Alert:
    """
    For endpoints scoped to one specific alert
    (PATCH .../alerts/{alert_id}). Patient authorization is already
    enforced by get_authorized_patient; this additionally confirms the
    requested alert_id actually belongs to that same patient.
    """
    alert = await db.get(Alert, alert_id)
    if alert is None or alert.patient_id != patient.id:
        raise _ALERT_NOT_FOUND
    return alert
