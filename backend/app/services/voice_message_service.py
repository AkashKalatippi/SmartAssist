"""
Voice Message Service: Handles recording, storage, streaming, rate-limiting,
and delivery receipts for patient-caretaker voice communication.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Response, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.alert_registry import AlertType
from app.models.alert import AlertSeverity
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.user import User
from app.models.voice_message import VoiceMessage, VoiceMessageSenderRole, VoiceMessageStatus
from app.schemas.voice_message import VoiceMessageListResponse, VoiceMessageResponse
from app.services import alert_service, notification_service

MAX_AUDIO_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB limit
MAX_DURATION_SECONDS = 60.0             # 60s max per message
MAX_MESSAGES_PER_HOUR = 5               # Max 5 notes/hr/patient to prevent spam

ALLOWED_MIME_PREFIXES = ("audio/", "video/webm", "video/mp4")


async def check_patient_rate_limit(db: AsyncSession, patient_id: uuid.UUID) -> None:
    """Enforces max 5 messages per hour per patient for voice note spam prevention."""
    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    stmt = (
        select(func.count(VoiceMessage.id))
        .where(
            VoiceMessage.patient_id == patient_id,
            VoiceMessage.sender_role == VoiceMessageSenderRole.PATIENT,
            VoiceMessage.created_at >= one_hour_ago,
        )
    )
    res = await db.execute(stmt)
    count = res.scalar() or 0
    if count >= MAX_MESSAGES_PER_HOUR:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit reached: Maximum {MAX_MESSAGES_PER_HOUR} voice messages per hour. Please wait before recording again.",
        )


async def save_patient_voice_message(
    db: AsyncSession,
    patient_id: uuid.UUID,
    audio_bytes: bytes,
    mime_type: str = "audio/webm",
    duration_seconds: float = 0.0,
) -> VoiceMessage:
    """Validates and persists a patient voice note, dispatching a caregiver alert."""
    await check_patient_rate_limit(db, patient_id)

    if not audio_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio recording is empty.",
        )

    size = len(audio_bytes)
    if size > MAX_AUDIO_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Audio recording size ({size} bytes) exceeds 2 MB limit.",
        )

    # Sanitize duration
    duration = min(max(float(duration_seconds), 0.5), MAX_DURATION_SECONDS)

    # Create VoiceMessage
    msg = VoiceMessage(
        id=uuid.uuid4(),
        patient_id=patient_id,
        sender_role=VoiceMessageSenderRole.PATIENT,
        sender_user_id=None,
        mime_type=mime_type or "audio/webm",
        duration_seconds=round(duration, 1),
        size_bytes=size,
        audio_data=audio_bytes,
        text_content=None,
        status=VoiceMessageStatus.SENT,
        created_at=datetime.now(timezone.utc),
    )
    db.add(msg)
    await db.flush()

    # Emit caregiver notification
    patient_res = await db.execute(select(Patient).where(Patient.id == patient_id))
    patient = patient_res.scalar_one_or_none()
    patient_name = patient.name if patient else "Patient"

    alert = await alert_service.create_alert(
        db,
        patient_id=patient_id,
        alert_type=AlertType.VOICE_MESSAGE.value,
        severity=AlertSeverity.LOW,
        reason=f"{patient_name} sent a new voice message ({round(duration, 1)}s).",
    )
    await notification_service.notify_caregivers_of_alert(
        db, alert, message=f"New voice message from {patient_name}."
    )

    await db.commit()
    await db.refresh(msg)
    return msg


async def save_caregiver_voice_message(
    db: AsyncSession,
    patient_id: uuid.UUID,
    caregiver_user: User,
    audio_bytes: bytes | None = None,
    mime_type: str = "audio/webm",
    duration_seconds: float = 0.0,
    text_content: str | None = None,
) -> VoiceMessage:
    """Validates and persists a caretaker reply (audio note or text message for speech synthesis)."""
    if not audio_bytes and not (text_content and text_content.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either voice recording or text message content must be provided.",
        )

    size = len(audio_bytes) if audio_bytes else 0
    if size > MAX_AUDIO_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Audio recording size ({size} bytes) exceeds 2 MB limit.",
        )

    duration = min(max(float(duration_seconds), 0.0), MAX_DURATION_SECONDS) if audio_bytes else 0.0

    msg = VoiceMessage(
        id=uuid.uuid4(),
        patient_id=patient_id,
        sender_role=VoiceMessageSenderRole.CAREGIVER,
        sender_user_id=caregiver_user.id,
        mime_type=mime_type or "audio/webm",
        duration_seconds=round(duration, 1),
        size_bytes=size,
        audio_data=audio_bytes,
        text_content=text_content.strip() if text_content else None,
        status=VoiceMessageStatus.SENT,
        created_at=datetime.now(timezone.utc),
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)

    if isinstance(db, AsyncSession):
        from app.services import user_notification_service

        preview_text = (
            msg.text_content
            if msg.text_content
            else f"Sent you a voice note ({round(msg.duration_seconds)}s)."
        )
        await user_notification_service.create_user_notifications_for_patient(
            db,
            patient_id,
            category="voice_message",
            event_type="VOICE_MESSAGE",
            severity="LOW",
            title=f"Message from {caregiver_user.name or 'Caretaker'}",
            body=preview_text,
            action_url="/patient/home?tab=messages",
            metadata={"message_id": str(msg.id)},
            include_caregivers=False,
            include_patient=True,
        )
        await db.commit()

    return msg


async def get_patient_conversation_messages(
    db: AsyncSession,
    patient_id: uuid.UUID,
    limit: int = 50,
    before_id: uuid.UUID | None = None,
    viewer_role: VoiceMessageSenderRole | None = None,
) -> tuple[list[VoiceMessage], bool, uuid.UUID | None, int]:
    """Retrieves conversation messages newest-first with cursor pagination and unread count."""
    clamped_limit = max(1, min(int(limit or 50), 100))

    stmt = select(VoiceMessage).where(
        VoiceMessage.patient_id == patient_id,
        VoiceMessage.deleted_at.is_(None),
    )

    if before_id is not None:
        cursor_res = await db.execute(
            select(VoiceMessage.id, VoiceMessage.created_at).where(
                VoiceMessage.id == before_id,
                VoiceMessage.patient_id == patient_id,
                VoiceMessage.deleted_at.is_(None),
            )
        )
        cursor_row = cursor_res.first()
        if cursor_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Cursor message not found.",
            )
        cursor_id, cursor_created_at = cursor_row
        stmt = stmt.where(
            or_(
                VoiceMessage.created_at < cursor_created_at,
                and_(
                    VoiceMessage.created_at == cursor_created_at,
                    VoiceMessage.id < cursor_id,
                ),
            )
        )

    stmt = stmt.order_by(VoiceMessage.created_at.desc(), VoiceMessage.id.desc()).limit(
        clamped_limit + 1
    )
    res = await db.execute(stmt)
    rows = list(res.scalars().all())
    has_more = len(rows) > clamped_limit
    items = rows[:clamped_limit]
    next_before_id = items[-1].id if has_more and items else None

    unread_count = 0
    if viewer_role is not None:
        target_sender = (
            VoiceMessageSenderRole.CAREGIVER
            if viewer_role == VoiceMessageSenderRole.PATIENT
            else VoiceMessageSenderRole.PATIENT
        )
        unread_stmt = select(func.count(VoiceMessage.id)).where(
            VoiceMessage.patient_id == patient_id,
            VoiceMessage.sender_role == target_sender,
            VoiceMessage.read_at.is_(None),
            VoiceMessage.deleted_at.is_(None),
        )
        unread_res = await db.execute(unread_stmt)
        unread_count = int(unread_res.scalar() or 0)

    return items, has_more, next_before_id, unread_count


async def serialize_voice_messages_response(
    db: AsyncSession,
    messages: list[VoiceMessage],
    has_more: bool,
    next_before_id: uuid.UUID | None,
    unread_count: int,
    *,
    patient_name: str,
    patient_self_label: str | None = None,
    audio_prefix: str,
) -> VoiceMessageListResponse:
    """Builds a paginated VoiceMessageListResponse while resolving caregiver display names."""
    user_ids = {m.sender_user_id for m in messages if m.sender_user_id}
    user_names: dict[uuid.UUID, str] = {}
    if user_ids:
        res = await db.execute(select(User.id, User.name).where(User.id.in_(user_ids)))
        user_names = {row[0]: row[1] for row in res.all()}

    items = [
        VoiceMessageResponse(
            id=m.id,
            patient_id=m.patient_id,
            sender_role=m.sender_role,
            sender_user_id=m.sender_user_id,
            sender_name=(
                (patient_self_label or patient_name)
                if m.sender_role == VoiceMessageSenderRole.PATIENT
                else (user_names.get(m.sender_user_id, "Caregiver") if m.sender_user_id else "Caregiver")
            ),
            mime_type=m.mime_type,
            duration_seconds=m.duration_seconds,
            size_bytes=m.size_bytes,
            text_content=m.text_content,
            status=m.status,
            created_at=m.created_at,
            listened_at=m.listened_at,
            read_at=m.read_at,
            audio_url=f"{audio_prefix}/{m.id}/audio" if m.audio_data else None,
        )
        for m in messages
    ]

    return VoiceMessageListResponse(
        items=items,
        has_more=has_more,
        next_before_id=next_before_id,
        unread_count=unread_count,
    )


def build_audio_range_response(msg: VoiceMessage, range_header: str | None = None) -> Response:
    """Streams authenticated audio with HTTP Range (206 Partial Content) and Content-Length support."""
    if not msg.audio_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No audio recording for this message.",
        )

    data = msg.audio_data
    total = len(data)
    base_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=3600",
    }

    if range_header and range_header.strip().lower().startswith("bytes="):
        spec = range_header.strip()[6:].split(",", 1)[0].strip()
        try:
            if spec.startswith("-"):
                suffix_len = int(spec[1:])
                if suffix_len <= 0:
                    raise ValueError("Invalid suffix length")
                start = max(0, total - suffix_len)
                end = total - 1
            else:
                parts = spec.split("-", 1)
                if len(parts) != 2 or not parts[0]:
                    raise ValueError("Invalid range format")
                start = int(parts[0])
                end = int(parts[1]) if parts[1] else total - 1
        except ValueError:
            return Response(
                status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
                headers={"Content-Range": f"bytes */{total}"},
            )

        if start < 0 or start >= total or end < start:
            return Response(
                status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
                headers={"Content-Range": f"bytes */{total}"},
            )

        end = min(end, total - 1)
        chunk = data[start : end + 1]
        return Response(
            content=chunk,
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=msg.mime_type,
            headers={
                **base_headers,
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {start}-{end}/{total}",
            },
        )

    return Response(
        content=data,
        status_code=status.HTTP_200_OK,
        media_type=msg.mime_type,
        headers={
            **base_headers,
            "Content-Length": str(total),
        },
    )


async def get_patient_incoming_messages(
    db: AsyncSession,
    patient_id: uuid.UUID,
    limit: int = 10,
) -> list[VoiceMessage]:
    """Retrieves incoming messages from caregiver to patient (newest first)."""
    stmt = (
        select(VoiceMessage)
        .where(
            VoiceMessage.patient_id == patient_id,
            VoiceMessage.sender_role == VoiceMessageSenderRole.CAREGIVER,
            VoiceMessage.deleted_at.is_(None),
        )
        .order_by(VoiceMessage.created_at.desc())
        .limit(limit)
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())


async def mark_message_as_listened(
    db: AsyncSession,
    message_id: uuid.UUID,
    patient_id: uuid.UUID | None = None,
) -> VoiceMessage:
    """Marks a voice note as LISTENED with timestamp receipt."""
    stmt = select(VoiceMessage).where(
        VoiceMessage.id == message_id,
        VoiceMessage.deleted_at.is_(None),
    )
    if patient_id:
        stmt = stmt.where(VoiceMessage.patient_id == patient_id)
    res = await db.execute(stmt)
    msg = res.scalar_one_or_none()
    if not msg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Voice message not found.",
        )

    if msg.status != VoiceMessageStatus.LISTENED:
        now = datetime.now(timezone.utc)
        msg.status = VoiceMessageStatus.LISTENED
        msg.listened_at = now
        if msg.read_at is None:
            msg.read_at = now
        await db.commit()
        await db.refresh(msg)

    return msg


async def mark_messages_read(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    reader_role: VoiceMessageSenderRole,
    viewer_user_id: uuid.UUID | None = None,
    message_ids: list[uuid.UUID] | None = None,
    up_to_id: uuid.UUID | None = None,
) -> tuple[list[uuid.UUID], int]:
    """
    N1-B: Marks visible incoming voice/text messages as read (server-driven) and
    syncs matching UserNotification rows to read so badges/bells stay consistent.
    """
    from sqlalchemy import update
    from app.models.user_notification import UserNotification

    target_sender = (
        VoiceMessageSenderRole.CAREGIVER
        if reader_role == VoiceMessageSenderRole.PATIENT
        else VoiceMessageSenderRole.PATIENT
    )
    now = datetime.now(timezone.utc)

    stmt = select(VoiceMessage).where(
        VoiceMessage.patient_id == patient_id,
        VoiceMessage.sender_role == target_sender,
        VoiceMessage.read_at.is_(None),
        VoiceMessage.deleted_at.is_(None),
    )

    if message_ids:
        stmt = stmt.where(VoiceMessage.id.in_(message_ids))
    elif up_to_id is not None:
        up_to_res = await db.execute(
            select(VoiceMessage.created_at).where(
                VoiceMessage.id == up_to_id,
                VoiceMessage.patient_id == patient_id,
                VoiceMessage.deleted_at.is_(None),
            )
        )
        up_to_ts = up_to_res.scalar_one_or_none()
        if up_to_ts is not None:
            stmt = stmt.where(VoiceMessage.created_at <= up_to_ts)

    res = await db.execute(stmt)
    to_mark = list(res.scalars().all())
    marked_ids = [m.id for m in to_mark]
    for m in to_mark:
        m.read_at = now

    # Sync matching UserNotification rows (voice_message category)
    notif_where = [
        UserNotification.patient_id == patient_id,
        UserNotification.category == "voice_message",
        UserNotification.read_at.is_(None),
    ]
    if viewer_user_id is not None:
        notif_where.append(UserNotification.user_id == viewer_user_id)
    await db.execute(
        update(UserNotification)
        .where(*notif_where)
        .values(read_at=now)
    )

    await db.commit()

    unread_stmt = select(func.count(VoiceMessage.id)).where(
        VoiceMessage.patient_id == patient_id,
        VoiceMessage.sender_role == target_sender,
        VoiceMessage.read_at.is_(None),
        VoiceMessage.deleted_at.is_(None),
    )
    remaining_unread = int((await db.execute(unread_stmt)).scalar() or 0)
    return marked_ids, remaining_unread


async def get_voice_message_by_id(
    db: AsyncSession,
    message_id: uuid.UUID,
    patient_id: uuid.UUID,
) -> VoiceMessage:
    """Fetches a voice message with strict patient ownership check."""
    stmt = select(VoiceMessage).where(
        VoiceMessage.id == message_id,
        VoiceMessage.patient_id == patient_id,
        VoiceMessage.deleted_at.is_(None),
    )
    res = await db.execute(stmt)
    msg = res.scalar_one_or_none()
    if not msg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Voice message not found.",
        )
    return msg


async def soft_delete_voice_message(
    db: AsyncSession,
    *,
    message_id: uuid.UUID,
    patient_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_role: VoiceMessageSenderRole,
) -> VoiceMessage:
    """Soft-deletes a voice or text message only if sent by the requesting user."""
    msg = await get_voice_message_by_id(db, message_id, patient_id)

    if msg.sender_role != actor_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own messages.",
        )

    if actor_role == VoiceMessageSenderRole.CAREGIVER and msg.sender_user_id != actor_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own messages.",
        )

    if actor_role == VoiceMessageSenderRole.PATIENT and msg.sender_user_id not in (None, actor_user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own messages.",
        )

    msg.deleted_at = datetime.now(timezone.utc)
    msg.deleted_by_user_id = actor_user_id
    await db.commit()
    await db.refresh(msg)
    return msg

