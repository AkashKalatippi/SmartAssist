"""
Registration and login business logic. Route handlers in
app/api/auth.py stay thin and call into these functions; this is the
only place that queries `users` for authentication purposes.

Error handling here raises fastapi.HTTPException directly rather than
a separate service-level exception type translated at the router —
a deliberate simplicity choice for a project this size.
"""

from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fastapi import HTTPException, status

from app.models.audit_log import AdminSession, AuditLog
from app.models.user import User, UserRole
from app.schemas.auth import (
    AdminLoginRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UnifiedTokenResponse,
)
from app.services.security import create_access_token, hash_password, verify_password, verify_totp


def normalize_email(email: str) -> str:
    """
    Consistent email normalization used identically by registration
    and login: trim surrounding whitespace, lowercase. This must never
    differ between the two, or a user could register with one casing
    and be unable to log in with another.
    """
    return email.strip().lower()


async def register_user(db: AsyncSession, payload: RegisterRequest) -> User:
    email = normalize_email(payload.email)

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        name=payload.name,
        email=email,
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        # Every self-registered account is a CAREGIVER. There is no
        # public path to create an ADMIN account.
        role=UserRole.CAREGIVER,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        # Guards the race between the check above and this insert
        # (two concurrent registrations with the same email); the
        # unique constraint on users.email is the real guarantee.
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> TokenResponse:
    """
    Caregiver / Admin login only. Rejects PATIENT accounts with the
    same generic 401 error to prevent role enumeration.
    """
    email = normalize_email(payload.email)

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    # Strict isolation: Patients cannot log in through the caregiver portal
    if user.role == UserRole.PATIENT:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    token = create_access_token(user_id=user.id, role=user.role.value)
    return TokenResponse(access_token=token)


async def authenticate_patient_user(db: AsyncSession, payload: LoginRequest) -> TokenResponse:
    """
    Patient-only login. Rejects CAREGIVER/ADMIN accounts with the
    same generic 401 error to prevent role enumeration.
    """
    email = normalize_email(payload.email)

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    # Strict isolation: Caregivers cannot log in through the patient portal
    if user.role != UserRole.PATIENT:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    token = create_access_token(user_id=user.id, role=UserRole.PATIENT.value)
    return TokenResponse(access_token=token)


async def authenticate_unified_user(db: AsyncSession, payload: LoginRequest) -> UnifiedTokenResponse:
    """
    N4 Unified Login: detects CAREGIVER or PATIENT role from the account and returns
    {access_token, role, must_change_password}. Rejects ADMIN accounts so admins
    must sign in through the dedicated admin sign-in endpoint.
    """
    email = normalize_email(payload.email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if user.role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    token = create_access_token(user_id=user.id, role=user.role.value)
    return UnifiedTokenResponse(
        access_token=token,
        role=user.role.value,
        must_change_password=bool(getattr(user, "must_change_password", False)),
    )


async def authenticate_admin_user(
    db: AsyncSession,
    payload: AdminLoginRequest,
    *,
    ip_address: str | None = None,
) -> UnifiedTokenResponse:
    """
    N4 Admin Login: ADMIN role only, lockout after 5 failed attempts, optional TOTP 2FA,
    separate JWT audience ('smartassist-admin'), short 60-min expiry, and immutable audit log.
    """
    email = normalize_email(payload.email)
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if user is not None and user.locked_until and now < user.locked_until:
        db.add(
            AuditLog(
                actor_user_id=user.id,
                actor_email=email,
                action="ADMIN_LOGIN",
                ip_address=ip_address,
                result="DENIED",
                details_json='{"reason":"account_locked"}',
                created_at=now,
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Admin account temporarily locked due to too many failed attempts. Try again later.",
        )

    if user is None or user.role != UserRole.ADMIN or not verify_password(payload.password, user.password_hash):
        if user is not None and user.role == UserRole.ADMIN:
            user.failed_login_attempts = int(user.failed_login_attempts or 0) + 1
            if user.failed_login_attempts >= 5:
                user.locked_until = now + timedelta(minutes=15)
            db.add(
                AuditLog(
                    actor_user_id=user.id,
                    actor_email=email,
                    action="ADMIN_LOGIN",
                    ip_address=ip_address,
                    result="DENIED",
                    details_json='{"reason":"bad_credentials"}',
                    created_at=now,
                )
            )
            await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin credentials.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    if user.totp_enabled and user.totp_secret:
        if not payload.totp_code or not verify_totp(user.totp_secret, payload.totp_code):
            db.add(
                AuditLog(
                    actor_user_id=user.id,
                    actor_email=email,
                    action="ADMIN_LOGIN",
                    ip_address=ip_address,
                    result="DENIED",
                    details_json='{"reason":"invalid_totp"}',
                    created_at=now,
                )
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Valid 2FA verification code required.",
            )

    user.failed_login_attempts = 0
    user.locked_until = None
    jti = str(uuid.uuid4())
    expires_minutes = 60
    db.add(
        AdminSession(
            user_id=user.id,
            jti=jti,
            expires_at=now + timedelta(minutes=expires_minutes),
            created_at=now,
        )
    )
    db.add(
        AuditLog(
            actor_user_id=user.id,
            actor_email=user.email,
            action="ADMIN_LOGIN",
            ip_address=ip_address,
            result="SUCCESS",
            created_at=now,
        )
    )
    await db.commit()

    token = create_access_token(
        user_id=user.id,
        role=UserRole.ADMIN.value,
        audience="smartassist-admin",
        jti=jti,
        expires_minutes=expires_minutes,
    )
    return UnifiedTokenResponse(
        access_token=token,
        role=UserRole.ADMIN.value,
        must_change_password=bool(user.must_change_password),
    )
