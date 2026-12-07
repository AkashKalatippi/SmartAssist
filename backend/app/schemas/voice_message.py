import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.voice_message import VoiceMessageSenderRole, VoiceMessageStatus


class VoiceMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    sender_role: VoiceMessageSenderRole
    sender_user_id: uuid.UUID | None = None
    sender_name: str | None = None
    mime_type: str
    duration_seconds: float
    size_bytes: int
    text_content: str | None = None
    status: VoiceMessageStatus
    created_at: datetime
    listened_at: datetime | None = None
    read_at: datetime | None = None
    audio_url: str | None = None


class VoiceMessageListResponse(BaseModel):
    items: list[VoiceMessageResponse]
    has_more: bool
    next_before_id: uuid.UUID | None = None
    unread_count: int = 0


class CaregiverTextReplyRequest(BaseModel):
    text_content: str


class VoiceMessagesReadRequest(BaseModel):
    message_ids: list[uuid.UUID] | None = None
    up_to_id: uuid.UUID | None = None


class VoiceMessagesReadResponse(BaseModel):
    marked_count: int
    message_ids: list[uuid.UUID]
    unread_count: int

