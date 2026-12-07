"""
Web Push subscription model.

Stores browser push subscriptions for caregivers. Used to deliver
real-time push notifications when the PWA is not in focus.
Subscriptions are per-user (not per-patient) — a caregiver receives
push notifications for all their patients.

VAPID keys must be configured in backend/.env as VAPID_PUBLIC_KEY,
VAPID_PRIVATE_KEY, and VAPID_SUBJECT. Push notifications are only
attempted when these are configured; if not, the system falls back
to in-app dashboard polling.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PushSubscription(UUIDPrimaryKeyMixin, Base):
    """
    A Web Push API subscription endpoint for a caregiver user.
    endpoint is unique — re-subscribing the same browser replaces the old row.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (
        Index("ix_push_subscriptions_user_id", "user_id"),
        UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default="now()", nullable=False
    )

