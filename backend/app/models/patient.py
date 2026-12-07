import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class PatientStatus(str, enum.Enum):
    """Small, stable lifecycle — a DB enum is appropriate here."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    ARCHIVED = "ARCHIVED"


class Patient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    A monitored person. NOT an authenticated system user: a patient
    never logs in and has no password. Caregiver access to a patient
    is granted only through PatientCaregiver; the patient's own
    tracking mechanism is a separate, deliberately non-login-based
    design handled in a later phase.

    date_of_birth (not a stored "age") is the stable source of truth;
    age is a derived value computed when needed rather than persisted,
    since a persisted age would silently go stale.
    """

    __tablename__ = "patients"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    medical_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[PatientStatus] = mapped_column(
        Enum(PatientStatus, name="patient_status"), nullable=False, default=PatientStatus.ACTIVE
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), unique=True, nullable=True
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_patient_pause_sharing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    approaching_boundary_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.85)
    curfew_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    curfew_start_time: Mapped[str] = mapped_column(String(5), nullable=False, default="22:00")
    curfew_end_time: Mapped[str] = mapped_column(String(5), nullable=False, default="06:00")
    curfew_timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")

    # N1-C: Persistent transition-based geofence state machine
    last_geofence_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    geofence_outside_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    geofence_reminder_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    geofence_last_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    geofence_snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    caregiver_links: Mapped[list["PatientCaregiver"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    emergency_contacts: Mapped[list["EmergencyContact"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    locations: Mapped[list["Location"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    safe_zones: Mapped[list["SafeZone"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    ml_results: Mapped[list["MLResult"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    medications: Mapped[list["Medication"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    medication_schedules: Mapped[list["MedicationSchedule"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    medication_doses: Mapped[list["MedicationDose"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
    voice_messages: Mapped[list["VoiceMessage"]] = relationship(
        back_populates="patient", passive_deletes=True
    )
