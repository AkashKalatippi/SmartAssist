import enum

from datetime import datetime
from sqlalchemy import Boolean, DateTime, Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class UserRole(str, enum.Enum):
    """Small, stable set — a DB enum is appropriate here."""

    ADMIN = "ADMIN"
    CAREGIVER = "CAREGIVER"
    PATIENT = "PATIENT"


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    An authenticated caregiver/authorized dashboard user.

    This is NOT the monitored patient — patients have no login and
    are represented by the separate Patient model. A user's access to
    specific patients is granted through PatientCaregiver, not through
    any column on this table.
    """

    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # Only ever a hash. Hashing itself is implemented in the auth phase.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), nullable=False, default=UserRole.CAREGIVER
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    patient_links: Mapped[list["PatientCaregiver"]] = relationship(
        back_populates="user", passive_deletes=True
    )
    device_tokens: Mapped[list["DeviceToken"]] = relationship(
        back_populates="user", passive_deletes=True
    )
