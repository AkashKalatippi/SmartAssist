import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class AlertSeverity(str, enum.Enum):
    """Small, stable set — a DB enum is appropriate here."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class AlertStatus(str, enum.Enum):
    """Fixed lifecycle — a DB enum is appropriate here."""

    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class Alert(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    A system-generated alert for a patient.

    `alert_type` is deliberately a plain string, not a DB enum: the
    set of alert types is expected to grow as the risk-detection
    engine (a later phase) evolves, and a Postgres enum requires a
    migration to add each new value. `severity` and `status` ARE DB
    enums because that lifecycle is fixed by this phase's design and
    unlikely to change.

    `occurred_at` is the time of the triggering observation (e.g. the
    location reading that caused this alert), which can differ
    slightly from `created_at` (when this row was inserted) due to
    processing delay.
    """

    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_patient_status", "patient_id", "status"),
        Index("ix_alerts_patient_occurred_at", "patient_id", "occurred_at"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity, name="alert_severity"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Free-text reference to the risk event/reasoning that produced
    # this alert. Not a foreign key: no risk_events table exists yet
    # (the Risk Detection Engine is a later phase), and this project
    # deliberately avoids adding that table before it is needed.
    related_risk_event: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus, name="alert_status"), nullable=False, default=AlertStatus.ACTIVE
    )

    patient: Mapped["Patient"] = relationship(back_populates="alerts", passive_deletes=True)
    notification_logs: Mapped[list["NotificationLog"]] = relationship(
        back_populates="alert", passive_deletes=True
    )
