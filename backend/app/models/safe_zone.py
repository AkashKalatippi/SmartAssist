import uuid
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class SafeZone(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    A caregiver-defined geographic boundary for a patient, stored as a
    center point (latitude/longitude) plus a radius in meters.

    Google Maps is only the UI a caregiver uses to pick this point
    (search address, drag marker, preview) — what is actually stored
    here is always plain numeric coordinates, never a textual address
    or a map-provider-specific shape.
    """

    __tablename__ = "safe_zones"
    __table_args__ = (
        CheckConstraint("radius_meters > 0", name="ck_safe_zones_radius_positive"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    radius_meters: Mapped[Decimal] = mapped_column(Numeric(9, 2), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    active_start_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    active_end_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    active_days: Mapped[str | None] = mapped_column(String(64), nullable=True)

    patient: Mapped["Patient"] = relationship(back_populates="safe_zones", passive_deletes=True)
