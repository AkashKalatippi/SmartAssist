"""
Caregiver Voice Messages Router: Scoped to caregiver-patient link authorization.
Allows caregivers to listen to patient voice notes, reply with voice notes or
text messages for client-side speech synthesis, and track listen receipts.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_caregiver_access
from app.db.session import get_db
from app.models.patient import Patient
from app.models.user import User
from app.models.voice_message import VoiceMessage, VoiceMessageSenderRole, VoiceMessageStatus
from app.schemas.voice_message import (
    VoiceMessageListResponse,
    VoiceMessageResponse,
    VoiceMessagesReadRequest,
    VoiceMessagesReadResponse,
)
from app.services import sse_service, voice_message_service

router = APIRouter(prefix="/api/patients/{patient_id}/voice-messages", tags=["voice-messages"])


@router.get("", response_model=VoiceMessageListResponse)
async def list_voice_messages(
    patient_id: uuid.UUID,
    limit: int = 50,
    before_id: uuid.UUID | None = None,
    patient: Patient = Depends(require_caregiver_access),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessageListResponse:
    """Lists conversation voice notes newest-first with cursor pagination."""
    messages, has_more, next_before_id, unread_count = (
        await voice_message_service.get_patient_conversation_messages(
            db,
            patient.id,
            limit=limit,
            before_id=before_id,
            viewer_role=VoiceMessageSenderRole.CAREGIVER,
        )
    )
    return await voice_message_service.serialize_voice_messages_response(
        db,
        messages,
        has_more,
        next_before_id,
        unread_count,
        patient_name=patient.name,
        audio_prefix=f"/api/patients/{patient.id}/voice-messages",
    )


@router.post("", response_model=VoiceMessageResponse)
async def send_caregiver_voice_or_text_message(
    patient_id: uuid.UUID,
    audio_file: UploadFile | None = File(None),
    duration_seconds: float = Form(0.0),
    text_content: str | None = Form(None),
    patient: Patient = Depends(require_caregiver_access),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessageResponse:
    """Caregiver replies with either a voice recording or a text message for speech synthesis."""
    audio_bytes = None
    mime_type = "audio/webm"
    if audio_file:
        audio_bytes = await audio_file.read()
        mime_type = audio_file.content_type or "audio/webm"

    msg = await voice_message_service.save_caregiver_voice_message(
        db=db,
        patient_id=patient.id,
        caregiver_user=current_user,
        audio_bytes=audio_bytes,
        mime_type=mime_type,
        duration_seconds=duration_seconds,
        text_content=text_content,
    )

    await sse_service.publish_patient_event(
        db,
        patient.id,
        "voice_message",
        {
            "message_id": str(msg.id),
            "sender_role": "CAREGIVER",
            "sender_name": current_user.name or "Caregiver",
            "text_content": msg.text_content,
        },
    )

    return VoiceMessageResponse(
        id=msg.id,
        patient_id=msg.patient_id,
        sender_role=msg.sender_role,
        sender_user_id=msg.sender_user_id,
        sender_name=current_user.name or "Caregiver",
        mime_type=msg.mime_type,
        duration_seconds=msg.duration_seconds,
        size_bytes=msg.size_bytes,
        text_content=msg.text_content,
        status=msg.status,
        created_at=msg.created_at,
        listened_at=msg.listened_at,
        audio_url=f"/api/patients/{patient.id}/voice-messages/{msg.id}/audio" if msg.audio_data else None,
    )


@router.get("/{message_id}/audio")
async def stream_voice_message_audio(
    patient_id: uuid.UUID,
    message_id: uuid.UUID,
    range_header: str | None = Header(default=None, alias="Range"),
    patient: Patient = Depends(require_caregiver_access),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Streams authenticated voice message audio with Range and Content-Length headers."""
    msg = await voice_message_service.get_voice_message_by_id(db, message_id, patient.id)
    return voice_message_service.build_audio_range_response(msg, range_header)


@router.post("/{message_id}/listened", response_model=VoiceMessageResponse)
async def caregiver_mark_message_listened(
    patient_id: uuid.UUID,
    message_id: uuid.UUID,
    patient: Patient = Depends(require_caregiver_access),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessageResponse:
    """Caregiver confirms having listened to the patient voice message."""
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
        sender_name=patient.name if msg.sender_role == VoiceMessageSenderRole.PATIENT else current_user.name,
        mime_type=msg.mime_type,
        duration_seconds=msg.duration_seconds,
        size_bytes=msg.size_bytes,
        text_content=msg.text_content,
        status=msg.status,
        created_at=msg.created_at,
        listened_at=msg.listened_at,
        audio_url=f"/api/patients/{patient.id}/voice-messages/{msg.id}/audio" if msg.audio_data else None,
    )


@router.post("/read", response_model=VoiceMessagesReadResponse)
async def caregiver_mark_messages_read(
    patient_id: uuid.UUID,
    payload: VoiceMessagesReadRequest | None = None,
    patient: Patient = Depends(require_caregiver_access),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VoiceMessagesReadResponse:
    """Batch-marks incoming patient voice/text messages and matching notifications as read."""
    marked_ids, remaining_unread = await voice_message_service.mark_messages_read(
        db,
        patient_id=patient.id,
        reader_role=VoiceMessageSenderRole.CAREGIVER,
        viewer_user_id=current_user.id,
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


@router.delete("/{message_id}")
async def caregiver_delete_voice_message(
    patient_id: uuid.UUID,
    message_id: uuid.UUID,
    patient: Patient = Depends(require_caregiver_access),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Soft-deletes the caregiver's own voice or text message."""
    msg = await voice_message_service.soft_delete_voice_message(
        db,
        message_id=message_id,
        patient_id=patient.id,
        actor_user_id=current_user.id,
        actor_role=VoiceMessageSenderRole.CAREGIVER,
    )
    await sse_service.publish_patient_event(
        db,
        patient.id,
        "voice_message",
        {"action": "deleted", "message_id": str(msg.id)},
    )
    return {"deleted": True, "message_id": str(msg.id)}

