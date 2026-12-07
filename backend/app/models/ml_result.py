import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import UUIDPrimaryKeyMixin


class MLAlgorithm(str, enum.Enum):
    """Only two algorithms exist in this design — a DB enum is appropriate here."""

    KMEANS = "KMEANS"
    ISOLATION_FOREST = "ISOLATION_FOREST"


class MLResult(UUIDPrimaryKeyMixin, Base):
    """
    Output of one ML pipeline run for one patient/observation.
    Append-only: a result is never edited after it is computed (hence
    `processed_at` only, no updated_at).

    K-Means and Isolation Forest produce different outputs, so the
    algorithm-specific columns (cluster_id, is_anomaly, anomaly_score,
    distance_value) are all nullable — only the columns relevant to
    `algorithm` are populated for a given row. A single row never
    means "this cluster/score is definitively normal or dangerous";
    that interpretation belongs to the Risk Detection Engine
    (a later phase), not to this table.
    """

    __tablename__ = "ml_results"
    __table_args__ = (
        Index("ix_ml_results_patient_processed_at", "patient_id", "processed_at"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="RESTRICT"), nullable=False
    )
    # Nullable + ON DELETE SET NULL: if a raw location row is ever
    # pruned by a future data-retention policy, the ML result it
    # produced can still remain as a historical/audit record.
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    algorithm: Mapped[MLAlgorithm] = mapped_column(Enum(MLAlgorithm, name="ml_algorithm"), nullable=False)
    # K-Means output: which mathematical cluster this observation fell
    # into. Not present for Isolation Forest rows.
    cluster_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Isolation Forest output: flagged as an anomaly relative to
    # learned movement patterns. Not present for K-Means rows.
    is_anomaly: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    anomaly_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(8, 5), nullable=True)
    # Generic distance/similarity value (e.g. distance to a K-Means
    # centroid); meaning depends on `algorithm`.
    distance_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 6), nullable=True)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    patient: Mapped["Patient"] = relationship(back_populates="ml_results", passive_deletes=True)
    location: Mapped[Optional["Location"]] = relationship(back_populates="ml_results", passive_deletes=True)
