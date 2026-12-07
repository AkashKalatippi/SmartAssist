"""
Unified User Notification & Preference Service (B3):
Persists per-user notifications, respects mute categories and quiet hours
(except CRITICAL events like SOS), and broadcasts live SSE frames.
"""

from __future__ import annotations

from datetime import datetime, time, timezone
import json
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.user_notification import UserNotification, UserPreference
from app.schemas.user_notification import UserPreferenceResponse, UserPreferenceUpdate
from app.services import sse_service


def _parse_hhmm(hhmm: str) -> time:
    try:
        parts = hhmm.split(":")
        return time(int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return time(22, 0)


def is_in_quiet_hours(
    pref: UserPreference | None,
    severity: str,
    now_utc: datetime | None = None,
) -> bool:
    """Returns True when push/sound should be suppressed (CRITICAL always bypasses)."""
    if str(severity).upper() == "CRITICAL":
        return False
    if pref is None or not pref.quiet_hours_enabled:
        return False

    ref = now_utc or datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(settings.default_timezone)
        local_t = ref.astimezone(tz).time().replace(second=0, microsecond=0)
    except Exception:
        local_t = ref.time().replace(second=0, microsecond=0)

    start_t = _parse_hhmm(pref.quiet_hours_start or "22:00")
    end_t = _parse_hhmm(pref.quiet_hours_end or "07:00")
    if start_t == end_t:
        return False
    if start_t < end_t:
        return start_t <= local_t < end_t
    return local_t >= start_t or local_t < end_t


def _parse_muted_categories(pref: UserPreference | None) -> set[str]:
    if not pref or not pref.muted_categories:
        return set()
    try:
        raw = json.loads(pref.muted_categories)
        return {str(c).lower() for c in raw if isinstance(c, str)}
    except ValueError:
        return set()


def preference_to_response(pref: UserPreference | None) -> UserPreferenceResponse:
    if pref is None:
        return UserPreferenceResponse()
    muted = []
    if pref.muted_categories:
        try:
            raw = json.loads(pref.muted_categories)
            if isinstance(raw, list):
                muted = [str(x) for x in raw]
        except ValueError:
            muted = []
    return UserPreferenceResponse(
        push_enabled=pref.push_enabled,
        sound_enabled=pref.sound_enabled,
        quiet_hours_enabled=pref.quiet_hours_enabled,
        quiet_hours_start=pref.quiet_hours_start,
        quiet_hours_end=pref.quiet_hours_end,
        muted_categories=muted,
        locale=pref.locale,
        theme=pref.theme,
    )


async def get_or_create_preferences(
    db: AsyncSession, user_id: uuid.UUID
) -> UserPreference:
    res = await db.execute(select(UserPreference).where(UserPreference.user_id == user_id))
    pref = res.scalar_one_or_none()
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.add(pref)
        await db.commit()
        await db.refresh(pref)
    return pref


async def update_preferences(
    db: AsyncSession, user_id: uuid.UUID, payload: UserPreferenceUpdate
) -> UserPreference:
    pref = await get_or_create_preferences(db, user_id)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if k == "muted_categories" and v is not None:
            setattr(pref, k, json.dumps([str(x).lower() for x in v]))
        else:
            setattr(pref, k, v)
    pref.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(pref)
    return pref


async def create_user_notifications_for_patient(
    db: AsyncSession,
    patient_id: uuid.UUID,
    *,
    category: str,
    event_type: str,
    severity: str,
    title: str,
    body: str,
    action_url: str | None = None,
    metadata: dict | None = None,
    include_caregivers: bool = True,
    include_patient: bool = False,
) -> list[UserNotification]:
    """
    Creates persisted UserNotification rows for relevant users and fans out SSE frames.
    Caller may commit transaction or this flushes within caller's unit-of-work.
    """
    target_user_ids: list[uuid.UUID] = []
    if include_caregivers:
        cg_res = await db.execute(
            select(PatientCaregiver.user_id).where(
                PatientCaregiver.patient_id == patient_id,
                PatientCaregiver.is_active.is_(True),
            )
        )
        for row in cg_res.all():
            if row[0] and row[0] not in target_user_ids:
                target_user_ids.append(row[0])

    if include_patient:
        pt_res = await db.execute(select(Patient.user_id).where(Patient.id == patient_id))
        pt_uid = pt_res.scalar_one_or_none()
        if pt_uid and pt_uid not in target_user_ids:
            target_user_ids.append(pt_uid)

    if not target_user_ids:
        return []

    pref_res = await db.execute(
        select(UserPreference).where(UserPreference.user_id.in_(target_user_ids))
    )
    prefs_by_user = {p.user_id: p for p in pref_res.scalars().all()}

    now = datetime.now(timezone.utc)
    meta_str = json.dumps(metadata, default=str) if metadata else None
    created: list[UserNotification] = []
    sse_targets: list[tuple[uuid.UUID, UserNotification, bool]] = []

    for uid in target_user_ids:
        pref = prefs_by_user.get(uid)
        muted_cats = _parse_muted_categories(pref)
        if str(severity).upper() != "CRITICAL" and category.lower() in muted_cats:
            continue

        item = UserNotification(
            user_id=uid,
            patient_id=patient_id,
            category=category,
            event_type=event_type,
            severity=str(severity).upper(),
            title=title,
            body=body,
            action_url=action_url,
            metadata_json=meta_str,
            created_at=now,
        )
        db.add(item)
        created.append(item)
        quiet_suppressed = is_in_quiet_hours(pref, severity, now)
        sse_targets.append((uid, item, quiet_suppressed))

    await db.flush()

    for uid, item, quiet_suppressed in sse_targets:
        sse_service.publish_to_users(
            [uid],
            "notification",
            {
                "id": str(item.id),
                "patient_id": str(patient_id),
                "category": item.category,
                "event_type": item.event_type,
                "severity": item.severity,
                "title": item.title,
                "body": item.body,
                "action_url": item.action_url,
                "quiet_suppressed": quiet_suppressed,
                "created_at": item.created_at.isoformat(),
            },
        )

    return created


async def list_user_notifications(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    limit: int = 30,
    offset: int = 0,
    unread_only: bool = False,
    category: str | None = None,
) -> tuple[list[UserNotification], int, bool]:
    clamped_limit = max(1, min(int(limit or 30), 100))
    clamped_offset = max(0, int(offset or 0))

    stmt = select(UserNotification).where(UserNotification.user_id == user_id)
    if unread_only:
        stmt = stmt.where(UserNotification.read_at.is_(None))
    if category:
        stmt = stmt.where(UserNotification.category == category)

    stmt = (
        stmt.order_by(UserNotification.created_at.desc(), UserNotification.id.desc())
        .limit(clamped_limit + 1)
        .offset(clamped_offset)
    )
    res = await db.execute(stmt)
    rows = list(res.scalars().all())
    has_more = len(rows) > clamped_limit
    items = rows[:clamped_limit]

    unread_res = await db.execute(
        select(func.count(UserNotification.id)).where(
            UserNotification.user_id == user_id,
            UserNotification.read_at.is_(None),
        )
    )
    unread_count = int(unread_res.scalar() or 0)
    return items, unread_count, has_more


async def mark_notifications_read(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    notification_ids: list[uuid.UUID] | None = None,
    mark_all: bool = False,
) -> tuple[int, int]:
    now = datetime.now(timezone.utc)
    stmt = (
        update(UserNotification)
        .where(
            UserNotification.user_id == user_id,
            UserNotification.read_at.is_(None),
        )
        .values(read_at=now)
    )
    if not mark_all:
        if not notification_ids:
            unread_res = await db.execute(
                select(func.count(UserNotification.id)).where(
                    UserNotification.user_id == user_id,
                    UserNotification.read_at.is_(None),
                )
            )
            return 0, int(unread_res.scalar() or 0)
        stmt = stmt.where(UserNotification.id.in_(notification_ids))

    res = await db.execute(stmt)
    await db.commit()

    unread_res = await db.execute(
        select(func.count(UserNotification.id)).where(
            UserNotification.user_id == user_id,
            UserNotification.read_at.is_(None),
        )
    )
    return int(res.rowcount or 0), int(unread_res.scalar() or 0)
