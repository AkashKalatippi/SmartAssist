"""
N4 Admin API Router (/api/admin/*):
Strictly restricted to UserRole.ADMIN with dedicated audience JWTs ('smartassist-admin'),
immutable audit logging, safeguards against self-deletion/last-admin removal,
no secret/hash exposure, and pagination caps.
"""

from __future__ import annotations

import csv
import io
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.api.health import get_scheduler_heartbeat
from app.core.config import settings
from app.db.session import get_db
from app.models.alert import Alert, AlertStatus
from app.models.audit_log import AuditLog, PlatformSetting
from app.models.b7_features import CheckIn, LiveShareLink
from app.models.location import Location
from app.models.medication import DoseStatus, Medication, MedicationDose
from app.models.ml_result import MLResult
from app.models.notification_log import NotificationLog
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.safe_zone import SafeZone
from app.models.sos_event import SOSEvent
from app.models.tracking_credential import TrackingCredential
from app.models.user import User, UserRole
from app.models.voice_message import VoiceMessage
from app.services import patient_service, tracking_service, voice_message_service
from app.services.auth_service import normalize_email
from app.services.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _audit(
    db: AsyncSession,
    admin_user: User,
    request: Request,
    *,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    result: str = "SUCCESS",
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=admin_user.id,
            actor_email=admin_user.email,
            action=action,
            target_type=target_type,
            target_id=target_id,
            ip_address=request.client.host if request.client else None,
            result=result,
            details_json=json.dumps(details) if details else None,
            created_at=datetime.now(timezone.utc),
        )
    )


def _user_summary(u: User) -> dict[str, Any]:
    return {
        "id": str(u.id),
        "name": u.name,
        "email": u.email,
        "phone": u.phone,
        "role": u.role.value,
        "is_active": bool(u.is_active),
        "must_change_password": bool(getattr(u, "must_change_password", False)),
        "totp_enabled": bool(getattr(u, "totp_enabled", False)),
        "created_at": u.created_at.isoformat() if u.created_at else None,
    }


class AdminUserCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=30)
    role: UserRole = UserRole.CAREGIVER


class AdminUserUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    role: UserRole | None = None
    is_active: bool | None = None


class AdminSettingsUpdateRequest(BaseModel):
    geofence_hysteresis_meters: float | None = Field(default=None, ge=5.0, le=100.0)
    geofence_reminder_interval_minutes: int | None = Field(default=None, ge=1, le=120)
    geofence_max_reminders: int | None = Field(default=None, ge=1, le=20)
    sos_cancel_window_seconds: int | None = Field(default=None, ge=3, le=60)
    location_updates_stopped_after_minutes: int | None = Field(default=None, ge=1, le=120)


@router.get("/stats")
async def admin_dashboard_stats(
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    active_sharing_cutoff = now - timedelta(minutes=5)

    role_rows = (
        await db.execute(select(User.role, func.count(User.id)).group_by(User.role))
    ).all()
    users_by_role = {r.value: int(cnt) for r, cnt in role_rows}

    total_patients = int((await db.execute(select(func.count(Patient.id)))).scalar() or 0)
    active_patients = int(
        (await db.execute(select(func.count(Patient.id)).where(Patient.status == PatientStatus.ACTIVE))).scalar() or 0
    )
    active_sharing_now = int(
        (
            await db.execute(
                select(func.count(func.distinct(Location.patient_id))).where(
                    Location.timestamp >= active_sharing_cutoff
                )
            )
        ).scalar()
        or 0
    )
    open_alerts = int(
        (await db.execute(select(func.count(Alert.id)).where(Alert.status == AlertStatus.ACTIVE))).scalar() or 0
    )
    open_sos = int(
        (await db.execute(select(func.count(SOSEvent.id)).where(SOSEvent.status == "ACTIVE"))).scalar() or 0
    )
    missed_doses = int(
        (
            await db.execute(
                select(func.count(MedicationDose.id)).where(
                    MedicationDose.status == DoseStatus.MISSED,
                    MedicationDose.due_at >= today_start,
                )
            )
        ).scalar()
        or 0
    )
    messages_today = int(
        (
            await db.execute(
                select(func.count(VoiceMessage.id)).where(
                    VoiceMessage.created_at >= today_start,
                    VoiceMessage.deleted_at.is_(None),
                )
            )
        ).scalar()
        or 0
    )

    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    return {
        "users_by_role": users_by_role,
        "total_patients": total_patients,
        "active_patients": active_patients,
        "active_sharing_now": active_sharing_now,
        "open_alerts": open_alerts,
        "open_sos": open_sos,
        "missed_doses_today": missed_doses,
        "messages_today": messages_today,
        "database_ok": db_ok,
        "scheduler_last_tick": get_scheduler_heartbeat(),
        "version": settings.app_version,
    }


@router.get("/users")
async def admin_list_users(
    search: str | None = Query(default=None),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(User)
    count_stmt = select(func.count(User.id))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        cond = or_(User.name.ilike(pat), User.email.ilike(pat))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    if role is not None:
        stmt = stmt.where(User.role == role)
        count_stmt = count_stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
        count_stmt = count_stmt.where(User.is_active.is_(is_active))

    total = int((await db.execute(count_stmt)).scalar() or 0)
    rows = (await db.execute(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": [_user_summary(u) for u in rows], "total": total, "limit": limit, "offset": offset}


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def admin_create_user(
    payload: AdminUserCreateRequest,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    if payload.role == UserRole.PATIENT:
        raise HTTPException(status_code=400, detail="Create patient accounts via patient creation workflow.")
    email = normalize_email(payload.email)
    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    u = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        phone=payload.phone,
        role=payload.role,
        is_active=True,
        must_change_password=payload.role == UserRole.ADMIN,
    )
    db.add(u)
    await db.flush()
    _audit(db, admin_user, request, action="ADMIN_CREATE_USER", target_type="user", target_id=str(u.id), details={"role": u.role.value})
    await db.commit()
    await db.refresh(u)
    return _user_summary(u)


@router.patch("/users/{user_id}")
async def admin_update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")

    if target.id == admin_user.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own admin account.")
    if target.id == admin_user.id and payload.role is not None and payload.role != UserRole.ADMIN:
        raise HTTPException(status_code=400, detail="You cannot demote your own admin account.")

    # Safeguard: never deactivate or demote the last active ADMIN
    removing_admin_access = (
        target.role == UserRole.ADMIN
        and target.is_active
        and ((payload.is_active is False) or (payload.role is not None and payload.role != UserRole.ADMIN))
    )
    if removing_admin_access:
        active_admins = int(
            (
                await db.execute(
                    select(func.count(User.id)).where(User.role == UserRole.ADMIN, User.is_active.is_(True))
                )
            ).scalar()
            or 0
        )
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Cannot deactivate or demote the last active admin.")

    if payload.name is not None:
        target.name = payload.name.strip()
    if payload.phone is not None:
        target.phone = payload.phone
    if payload.role is not None:
        target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active

    _audit(db, admin_user, request, action="ADMIN_UPDATE_USER", target_type="user", target_id=str(target.id))
    await db.commit()
    await db.refresh(target)
    return _user_summary(target)


@router.post("/users/{user_id}/reset-password")
async def admin_reset_user_password(
    user_id: uuid.UUID,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    temp_password = secrets.token_urlsafe(12)
    target.password_hash = hash_password(temp_password)
    target.must_change_password = True
    _audit(db, admin_user, request, action="ADMIN_RESET_USER_PASSWORD", target_type="user", target_id=str(target.id))
    await db.commit()
    return {
        "user_id": str(target.id),
        "email": target.email,
        "temporary_password": temp_password,
        "message": "Temporary password shown once. User must change password on login.",
    }


@router.delete("/users/{user_id}")
async def admin_delete_user(
    user_id: uuid.UUID,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.id == admin_user.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own admin account.")
    if target.role == UserRole.ADMIN and target.is_active:
        active_admins = int(
            (
                await db.execute(
                    select(func.count(User.id)).where(User.role == UserRole.ADMIN, User.is_active.is_(True))
                )
            ).scalar()
            or 0
        )
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Cannot delete the last active admin.")

    # If user is linked to a Patient, cascade delete the patient cleanly
    linked_patient = (await db.execute(select(Patient).where(Patient.user_id == target.id))).scalar_one_or_none()
    if linked_patient is not None:
        await patient_service.delete_or_unlink_patient(db, admin_user.id, linked_patient)
    else:
        await db.delete(target)
        await db.commit()

    _audit(db, admin_user, request, action="ADMIN_DELETE_USER", target_type="user", target_id=str(user_id))
    await db.commit()
    return {"deleted": True, "user_id": str(user_id)}


@router.get("/patients")
async def admin_list_patients(
    search: str | None = Query(default=None),
    status_filter: PatientStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(Patient)
    count_stmt = select(func.count(Patient.id))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(Patient.name.ilike(pat))
        count_stmt = count_stmt.where(Patient.name.ilike(pat))
    if status_filter is not None:
        stmt = stmt.where(Patient.status == status_filter)
        count_stmt = count_stmt.where(Patient.status == status_filter)

    total = int((await db.execute(count_stmt)).scalar() or 0)
    rows = (await db.execute(stmt.order_by(Patient.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    items = [
        {
            "id": str(p.id),
            "name": p.name,
            "status": p.status.value,
            "user_id": str(p.user_id) if p.user_id else None,
            "last_geofence_state": p.last_geofence_state,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in rows
    ]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/patients/{patient_id}")
async def admin_get_patient_detail(
    patient_id: uuid.UUID,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    p = await db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Patient not found.")

    cg_rows = (
        await db.execute(
            select(User.id, User.name, User.email, PatientCaregiver.role)
            .join(PatientCaregiver, PatientCaregiver.user_id == User.id)
            .where(PatientCaregiver.patient_id == p.id, PatientCaregiver.is_active.is_(True))
        )
    ).all()
    zones = (await db.execute(select(SafeZone).where(SafeZone.patient_id == p.id))).scalars().all()
    latest_loc = (
        await db.execute(
            select(Location).where(Location.patient_id == p.id).order_by(Location.timestamp.desc()).limit(1)
        )
    ).scalar_one_or_none()
    recent_alerts = (
        await db.execute(
            select(Alert).where(Alert.patient_id == p.id).order_by(Alert.occurred_at.desc()).limit(10)
        )
    ).scalars().all()

    return {
        "patient": {
            "id": str(p.id),
            "name": p.name,
            "status": p.status.value,
            "phone": p.phone,
            "address": p.address,
            "last_geofence_state": p.last_geofence_state,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        },
        "caregivers": [{"id": str(r.id), "name": r.name, "email": r.email, "role": r.role.value} for r in cg_rows],
        "safe_zones": [
            {
                "id": str(z.id),
                "name": z.name,
                "latitude": float(z.latitude),
                "longitude": float(z.longitude),
                "radius_meters": float(z.radius_meters),
                "is_active": bool(z.is_active),
            }
            for z in zones
        ],
        "latest_location": (
            {
                "latitude": float(latest_loc.latitude),
                "longitude": float(latest_loc.longitude),
                "timestamp": latest_loc.timestamp.isoformat(),
                "battery_level": float(latest_loc.battery_level) if latest_loc.battery_level is not None else None,
            }
            if latest_loc
            else None
        ),
        "recent_alerts": [
            {
                "id": str(a.id),
                "alert_type": a.alert_type,
                "severity": a.severity.value,
                "status": a.status.value,
                "reason": a.reason,
                "occurred_at": a.occurred_at.isoformat() if a.occurred_at else None,
            }
            for a in recent_alerts
        ],
    }


@router.delete("/patients/{patient_id}")
async def admin_delete_patient(
    patient_id: uuid.UUID,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    p = await db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    # Force permanent cascade delete regardless of linked caregiver count
    await db.execute(delete(PatientCaregiver).where(PatientCaregiver.patient_id == p.id))
    await db.flush()
    res = await patient_service.delete_or_unlink_patient(db, admin_user.id, p)
    _audit(db, admin_user, request, action="ADMIN_DELETE_PATIENT", target_type="patient", target_id=str(patient_id))
    await db.commit()
    return res


@router.post("/patients/{patient_id}/reset-password")
async def admin_reset_patient_password(
    patient_id: uuid.UUID,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    p = await db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    creds = await patient_service.reset_patient_password(db, p)
    _audit(db, admin_user, request, action="ADMIN_RESET_PATIENT_PASSWORD", target_type="patient", target_id=str(patient_id))
    await db.commit()
    return {"email": creds.email, "temporary_password": creds.password, "message": creds.message}


@router.delete("/patients/{patient_id}/tracking")
async def admin_revoke_tracking(
    patient_id: uuid.UUID,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    p = await db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Patient not found.")
    revoked = await tracking_service.revoke_active_tracking_credentials(db, p.id)
    _audit(db, admin_user, request, action="ADMIN_REVOKE_TRACKING", target_type="patient", target_id=str(patient_id))
    await db.commit()
    return {"revoked_count": revoked}


@router.get("/live-map")
async def admin_live_map(
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    patients = (await db.execute(select(Patient).where(Patient.status == PatientStatus.ACTIVE))).scalars().all()
    results: list[dict[str, Any]] = []
    for p in patients:
        loc = (
            await db.execute(
                select(Location).where(Location.patient_id == p.id).order_by(Location.timestamp.desc()).limit(1)
            )
        ).scalar_one_or_none()
        zones = (
            await db.execute(select(SafeZone).where(SafeZone.patient_id == p.id, SafeZone.is_active.is_(True)))
        ).scalars().all()
        results.append(
            {
                "id": str(p.id),
                "name": p.name,
                "last_geofence_state": p.last_geofence_state,
                "latest_location": (
                    {
                        "latitude": float(loc.latitude),
                        "longitude": float(loc.longitude),
                        "timestamp": loc.timestamp.isoformat(),
                    }
                    if loc
                    else None
                ),
                "safe_zones": [
                    {
                        "id": str(z.id),
                        "name": z.name,
                        "latitude": float(z.latitude),
                        "longitude": float(z.longitude),
                        "radius_meters": float(z.radius_meters),
                    }
                    for z in zones
                ],
            }
        )
    return results


@router.get("/alerts")
async def admin_list_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Alert).order_by(Alert.occurred_at.desc()).limit(limit).offset(offset))).scalars().all()
    return [
        {
            "id": str(a.id),
            "patient_id": str(a.patient_id),
            "alert_type": a.alert_type,
            "severity": a.severity.value,
            "status": a.status.value,
            "reason": a.reason,
            "occurred_at": a.occurred_at.isoformat() if a.occurred_at else None,
        }
        for a in rows
    ]


@router.get("/sos")
async def admin_list_sos(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(SOSEvent).order_by(SOSEvent.triggered_at.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": str(s.id),
            "patient_id": str(s.patient_id),
            "status": str(s.status),
            "triggered_at": s.triggered_at.isoformat() if s.triggered_at else None,
            "latitude": float(s.latitude) if s.latitude is not None else None,
            "longitude": float(s.longitude) if s.longitude is not None else None,
        }
        for s in rows
    ]


@router.get("/medications")
async def admin_list_medications(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Medication).order_by(Medication.created_at.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": str(m.id),
            "patient_id": str(m.patient_id),
            "name": m.name,
            "dosage": m.dosage,
            "is_active": bool(m.is_active),
        }
        for m in rows
    ]


@router.get("/voice-messages")
async def admin_list_voice_messages(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(VoiceMessage)
            .where(VoiceMessage.deleted_at.is_(None))
            .order_by(VoiceMessage.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": str(m.id),
            "patient_id": str(m.patient_id),
            "sender_role": m.sender_role.value,
            "mime_type": m.mime_type,
            "duration_seconds": m.duration_seconds,
            "text_content": m.text_content,
            "has_audio": bool(m.audio_data),
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in rows
    ]


@router.get("/voice-messages/{message_id}/audio")
async def admin_play_voice_message_audio(
    message_id: uuid.UUID,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    admin_user, _jti = admin_auth
    msg = await db.get(VoiceMessage, message_id)
    if msg is None or msg.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Voice message not found.")
    _audit(
        db,
        admin_user,
        request,
        action="ADMIN_PLAY_VOICE_MESSAGE",
        target_type="voice_message",
        target_id=str(message_id),
        details={"patient_id": str(msg.patient_id)},
    )
    await db.commit()
    return voice_message_service.build_audio_range_response(msg, request.headers.get("Range"))


@router.get("/notifications")
async def admin_list_notifications(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(NotificationLog).order_by(NotificationLog.created_at.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": str(n.id),
            "patient_id": str(n.patient_id),
            "channel": n.channel.value,
            "status": n.status.value,
            "message": n.message,
            "created_at": n.created_at.isoformat() if n.created_at else None,
        }
        for n in rows
    ]


@router.get("/ml-results")
async def admin_list_ml_results(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(MLResult).order_by(MLResult.analyzed_at.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": str(r.id),
            "patient_id": str(r.patient_id),
            "risk_level": r.risk_level.value,
            "risk_score": float(r.risk_score) if r.risk_score is not None else None,
            "analyzed_at": r.analyzed_at.isoformat() if r.analyzed_at else None,
        }
        for r in rows
    ]


@router.get("/share-links")
async def admin_list_share_links(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(LiveShareLink).order_by(LiveShareLink.created_at.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": str(s.id),
            "patient_id": str(s.patient_id),
            "label": s.label,
            "expires_at": s.expires_at.isoformat() if s.expires_at else None,
            "revoked_at": s.revoked_at.isoformat() if s.revoked_at else None,
        }
        for s in rows
    ]


@router.get("/check-ins")
async def admin_list_check_ins(
    limit: int = Query(default=50, ge=1, le=200),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(CheckIn).order_by(CheckIn.created_at.desc()).limit(limit))).scalars().all()
    return [
        {
            "id": str(c.id),
            "patient_id": str(c.patient_id),
            "status": c.status,
            "prompt_message": c.prompt_message,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in rows
    ]


@router.get("/settings")
async def admin_get_settings(
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    defaults = {
        "geofence_hysteresis_meters": settings.geofence_hysteresis_meters,
        "geofence_reminder_interval_minutes": settings.geofence_reminder_interval_minutes,
        "geofence_max_reminders": settings.geofence_max_reminders,
        "sos_cancel_window_seconds": settings.sos_cancel_window_seconds,
        "location_updates_stopped_after_minutes": settings.location_updates_stopped_after_minutes,
    }
    rows = (await db.execute(select(PlatformSetting))).scalars().all()
    for row in rows:
        try:
            defaults[row.key] = json.loads(row.value_json)
        except ValueError:
            pass
    return defaults


@router.patch("/settings")
async def admin_update_settings(
    payload: AdminSettingsUpdateRequest,
    request: Request,
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    admin_user, _jti = admin_auth
    updates = payload.model_dump(exclude_unset=True)
    now = datetime.now(timezone.utc)
    for k, v in updates.items():
        existing = await db.get(PlatformSetting, k)
        if existing:
            existing.value_json = json.dumps(v)
            existing.updated_by_user_id = admin_user.id
            existing.updated_at = now
        else:
            db.add(
                PlatformSetting(
                    key=k,
                    value_json=json.dumps(v),
                    updated_by_user_id=admin_user.id,
                    updated_at=now,
                )
            )
    _audit(db, admin_user, request, action="ADMIN_UPDATE_SETTINGS", target_type="settings", details=updates)
    await db.commit()
    return await admin_get_settings(admin_auth, db)


@router.get("/export")
async def admin_export_data(
    request: Request,
    resource: str = Query(default="users", pattern="^(users|patients|alerts)$"),
    fmt: str = Query(default="csv", alias="format", pattern="^(csv|json)$"),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    admin_user, _jti = admin_auth
    if resource == "users":
        rows = (await db.execute(select(User).order_by(User.created_at.desc()).limit(1000))).scalars().all()
        records = [_user_summary(u) for u in rows]
    elif resource == "patients":
        rows = (await db.execute(select(Patient).order_by(Patient.created_at.desc()).limit(1000))).scalars().all()
        records = [
            {"id": str(p.id), "name": p.name, "status": p.status.value, "created_at": p.created_at.isoformat() if p.created_at else None}
            for p in rows
        ]
    else:
        rows = (await db.execute(select(Alert).order_by(Alert.occurred_at.desc()).limit(1000))).scalars().all()
        records = [
            {
                "id": str(a.id),
                "patient_id": str(a.patient_id),
                "alert_type": a.alert_type,
                "severity": a.severity.value,
                "status": a.status.value,
                "occurred_at": a.occurred_at.isoformat() if a.occurred_at else None,
            }
            for a in rows
        ]

    _audit(db, admin_user, request, action="ADMIN_EXPORT", target_type=resource, details={"format": fmt, "count": len(records)})
    await db.commit()

    if fmt == "json":
        return Response(
            content=json.dumps(records, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="smartassist-{resource}.json"'},
        )

    buf = io.StringIO()
    if records:
        writer = csv.DictWriter(buf, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="smartassist-{resource}.csv"'},
    )


@router.get("/audit-logs")
async def admin_list_audit_logs(
    action: str | None = Query(default=None),
    actor_email: str | None = Query(default=None),
    result_filter: str | None = Query(default=None, alias="result"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_auth: tuple[User, str] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if actor_email:
        stmt = stmt.where(AuditLog.actor_email.ilike(f"%{actor_email.strip()}%"))
    if result_filter:
        stmt = stmt.where(AuditLog.result == result_filter)

    rows = (await db.execute(stmt.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {
        "items": [
            {
                "id": str(r.id),
                "actor_email": r.actor_email,
                "action": r.action,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "ip_address": r.ip_address,
                "result": r.result,
                "details_json": r.details_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
        "limit": limit,
        "offset": offset,
    }
