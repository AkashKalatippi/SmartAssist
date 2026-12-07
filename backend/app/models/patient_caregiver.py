import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin


class PatientCaregiver(UUIDPrimaryKeyMixin, Base):
    """
    Many-to-many assignment between a caregiver/authorized user and a
    patient: a user may be assigned to many patients, and a patient
    may have many assigned caregivers.

    A UUID surrogate key is used (rather than a composite
    user_id+patient_id primary key) for consistency with every other
    table in the schema; the unique constraint below is what actually
    prevents duplicate assignments.

    Deleting a user or patient row cascades only to these link rows
    (removing the assignment), never to the patient's historical data
    (locations/alerts/ml_results), which use RESTRICT instead.
    """

    __tablename__ = "patient_caregivers"
    __table_args__ = (
        UniqueConstraint("user_id", "patient_id", name="uq_patient_caregivers_user_patient"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="OWNER")

    user: Mapped["User"] = relationship(back_populates="patient_links", passive_deletes=True)
    patient: Mapped["Patient"] = relationship(back_populates="caregiver_links", passive_deletes=True)
