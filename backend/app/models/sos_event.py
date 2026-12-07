"""
SOS event model.

An SOS event is triggered by the patient from the patient portal.
It has a short cancellation window (SOS_CANCEL_WINDOW_SECONDS, default 10s)
during which the patient can cancel it themselves. After that window,
caregivers receive a CRITICAL alert and the SOS remains open until a
caregiver resolves it.

DISCLAIMER: This is a technical alert dispatch feature. It does not replace
contacting emergency services (112/911). Caregivers must decide independently
whether to involve emergency services.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class SOSEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    A patient-initiated SOS event.

    status values: 'active' | 'cancelled' | 'resolved'
    - 'active'    : SOS is live; caregivers should respond
    - 'cancelled' : Patient cancelled within cancel_deadline
    - 'resolved'  : Caregiver acknowledged and marked resolved
    """

    __tablename__ = "sos_events"
    __table_args__ = (
        Index("ix_sos_events_patient_id", "patient_id"),
        Index("ix_sos_events_patient_status", "patient_id", "status"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    latitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

