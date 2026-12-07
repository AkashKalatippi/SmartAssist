import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Enum, Float, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.base import Base


class VoiceMessageSenderRole(str, enum.Enum):
    PATIENT = "PATIENT"
    CAREGIVER = "CAREGIVER"


class VoiceMessageStatus(str, enum.Enum):
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    LISTENED = "LISTENED"


class VoiceMessage(Base):
    __tablename__ = "voice_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_role = Column(
        Enum(VoiceMessageSenderRole, name="voice_message_sender_role", create_type=False),
        nullable=False,
    )
    sender_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    mime_type = Column(String(50), nullable=False, default="audio/webm")
    duration_seconds = Column(Float, nullable=False, default=0.0)
    size_bytes = Column(Integer, nullable=False, default=0)
    audio_data = Column(LargeBinary, nullable=True)
    text_content = Column(Text, nullable=True)
    status = Column(
        Enum(VoiceMessageStatus, name="voice_message_status", create_type=False),
        nullable=False,
        default=VoiceMessageStatus.SENT,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    listened_at = Column(DateTime(timezone=True), nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    patient = relationship("Patient", back_populates="voice_messages", passive_deletes=True)
    sender_user = relationship("User", foreign_keys=[sender_user_id])
