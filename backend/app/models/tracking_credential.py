import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin


class TrackingCredential(UUIDPrimaryKeyMixin, Base):
    """
    A secure, revocable credential that lets a patient's tracking page
    submit GPS locations without any normal login. Deliberately
    separate from the caregiver JWT system — a patient never becomes a
    User row, and this credential carries no role or permission beyond
    "may submit locations for this one patient".

    Only a hash of the token is ever stored (see
    app/services/security.py: hash_tracking_token) — a fast
    cryptographic hash (SHA-256), not a slow password-hashing
    algorithm, because the token is a high-entropy random secret
    rather than a low-entropy user-chosen password: brute-force
    resistance from a slow hash isn't the relevant threat model, and a
    fast hash keeps every location submission cheap to authenticate.

    One active credential per patient (enforced by the partial unique
    index below): issuing a new credential revokes any existing one.
    This is the simpler of the two designs the project considered (one
    vs. multiple concurrent active credentials per patient), chosen
    per this phase's own preference for the simpler design when either
    is acceptable — see docs/patient-tracking.md.

    No automatic expiration in this first version: a credential stays
    active until a caregiver explicitly revokes it (or issues a
    replacement, which revokes it implicitly). This is intentional and
    documented, not an oversight.
    """

    __tablename__ = "tracking_credentials"
    __table_args__ = (
        # Enforces "one active credential per patient" at the database
        # level, not just in application logic — a partial index so
        # revoked/historical rows never conflict with each other.
        Index(
            "uq_tracking_credentials_active_patient",
            "patient_id",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # SHA-256 hex digest is always exactly 64 characters.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Updated on every accepted location submission — the basis a
    # later phase can use for "Tracking Active / Delayed / Offline"
    # dashboard status, without this phase building that logic itself.
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # One-directional on purpose (no Patient.tracking_credentials
    # collection) — nothing in this phase needs to list a patient's
    # credentials starting from the Patient side, matching the
    # project's existing convention of avoiding bidirectional
    # relationships that aren't actually used (see NotificationLog).
    patient: Mapped["Patient"] = relationship(passive_deletes=True)
