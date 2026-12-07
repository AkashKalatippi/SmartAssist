import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin


class Location(UUIDPrimaryKeyMixin, Base):
    """
    A single GPS observation for a patient. Append-only: once
    recorded, a location row is never edited (hence no updated_at),
    and `timestamp` is the time the GPS fix was captured on the
    patient's device — not necessarily identical to when the row was
    inserted (e.g. a queued/offline reading arriving late).

    latitude/longitude use NUMERIC rather than FLOAT so repeated
    storage/comparison never accumulates floating-point rounding
    error; 6 decimal places is ~0.11m precision, well beyond
    consumer GPS accuracy.
    """

    __tablename__ = "locations"
    __table_args__ = (
        # Covers "history for this patient" and "history for this
        # patient in this time range" queries; a separate single-column
        # index on patient_id would be redundant since it's the
        # leading column here.
        Index("ix_locations_patient_timestamp", "patient_id", "timestamp"),
        Index("ix_locations_patient_client_id", "patient_id", "client_id"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False
    )
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    accuracy: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    altitude: Mapped[Decimal | None] = mapped_column(Numeric(7, 2), nullable=True)
    speed: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    heading: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Battery / device status — all nullable; NULL means "not reported / unavailable".
    # battery_level is a fraction 0.0–1.0 (never a percentage, never guessed).
    battery_level: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    is_charging: Mapped[bool | None] = mapped_column(nullable=True)
    # is_heartbeat: True when the patient app sent a periodic keepalive without a
    # genuine movement event (lets the scheduler distinguish stationary from stopped).
    is_heartbeat: Mapped[bool] = mapped_column(nullable=False, default=False)

    patient: Mapped["Patient"] = relationship(back_populates="locations", passive_deletes=True)
    ml_results: Mapped[list["MLResult"]] = relationship(back_populates="location", passive_deletes=True)
