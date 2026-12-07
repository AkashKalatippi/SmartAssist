from fastapi import APIRouter, Depends, status, HTTPException, Request
import time
from collections import defaultdict
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import datetime, timezone
from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.audit_log import AdminSession, AuditLog
from app.models.user import User
from app.schemas.auth import (
    AdminLoginRequest,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UnifiedTokenResponse,
)
from app.schemas.user import UserResponse
from app.services import auth_service
from app.services.security import hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> User:
    return await auth_service.register_user(db, payload)


login_attempts = defaultdict(list)
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 60

@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    
    login_attempts[client_ip] = [t for t in login_attempts[client_ip] if now - t < WINDOW_SECONDS]
    
    if len(login_attempts[client_ip]) >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")
        
    login_attempts[client_ip].append(now)
    
    try:
        token = await auth_service.authenticate_user(db, payload)
        login_attempts[client_ip] = []
        return token
    except HTTPException:
        raise


@router.post("/patient/login", response_model=TokenResponse)
async def patient_login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()

    login_attempts[client_ip] = [t for t in login_attempts[client_ip] if now - t < WINDOW_SECONDS]

    if len(login_attempts[client_ip]) >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")

    login_attempts[client_ip].append(now)

    try:
        token = await auth_service.authenticate_patient_user(db, payload)
        login_attempts[client_ip] = []
        return token
    except HTTPException:
        raise


@router.post("/unified/login", response_model=UnifiedTokenResponse)
async def unified_login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)) -> UnifiedTokenResponse:
    """N4 Unified login for CAREGIVER and PATIENT accounts."""
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    login_attempts[client_ip] = [t for t in login_attempts[client_ip] if now - t < WINDOW_SECONDS]
    if len(login_attempts[client_ip]) >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")
    login_attempts[client_ip].append(now)

    res = await auth_service.authenticate_unified_user(db, payload)
    login_attempts[client_ip] = []
    return res


@router.post("/admin/login", response_model=UnifiedTokenResponse)
async def admin_login(payload: AdminLoginRequest, request: Request, db: AsyncSession = Depends(get_db)) -> UnifiedTokenResponse:
    """N4 Dedicated Admin sign-in with lockout, optional TOTP, and audit logging."""
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    login_attempts[f"admin:{client_ip}"] = [
        t for t in login_attempts[f"admin:{client_ip}"] if now - t < WINDOW_SECONDS
    ]
    if len(login_attempts[f"admin:{client_ip}"]) >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many admin login attempts. Please try again later.")
    login_attempts[f"admin:{client_ip}"].append(now)

    res = await auth_service.authenticate_admin_user(db, payload, ip_address=client_ip)
    login_attempts[f"admin:{client_ip}"] = []
    return res


@router.post("/admin/logout")
async def admin_logout(
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from sqlalchemy import update

    admin_user, jti = admin_auth
    now = datetime.now(timezone.utc)
    await db.execute(
        update(AdminSession)
        .where(AdminSession.jti == jti, AdminSession.user_id == admin_user.id)
        .values(revoked_at=now)
    )
    db.add(
        AuditLog(
            actor_user_id=admin_user.id,
            actor_email=admin_user.email,
            action="ADMIN_LOGOUT",
            ip_address=request.client.host if request.client else None,
            result="SUCCESS",
            created_at=now,
        )
    )
    await db.commit()
    return {"logged_out": True}


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect.")
    if len(payload.new_password) < 8:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="New password is too short.")
    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    await db.commit()
    return {"updated": True}


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
