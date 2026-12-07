import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin


class NotificationChannel(str, enum.Enum):
    """Small, stable set — a DB enum is appropriate here."""

    DASHBOARD = "DASHBOARD"
    EMAIL = "EMAIL"
    SMS = "SMS"
    WEB_PUSH = "WEB_PUSH"


class NotificationStatus(str, enum.Enum):
    """Fixed delivery lifecycle — a DB enum is appropriate here."""

    PENDING = "PENDING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class NotificationLog(UUIDPrimaryKeyMixin, Base):
    """
    One record per notification attempt for an alert. Each retry is a
    new row — an append-only log — rather than an update to a prior
    attempt, so the full delivery history for an alert stays visible.

    patient_id is redundant with alert.patient_id but is kept directly
    on this table so "all notifications for this patient" can be
    queried (for the caregiver dashboard) without a join through
    alerts.
    """

    __tablename__ = "notification_logs"

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alerts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    recipient: Mapped[str] = mapped_column(String(255), nullable=False)
    channel: Mapped[NotificationChannel] = mapped_column(
        Enum(NotificationChannel, name="notification_channel"), nullable=False
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[NotificationStatus] = mapped_column(
        Enum(NotificationStatus, name="notification_status"),
        nullable=False,
        default=NotificationStatus.PENDING,
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    alert: Mapped["Alert"] = relationship(back_populates="notification_logs", passive_deletes=True)
    # No reverse collection on Patient: avoids an unnecessary
    # bidirectional relationship for a table that's already reachable
    # via alert.patient.
    patient: Mapped["Patient"] = relationship(passive_deletes=True)
