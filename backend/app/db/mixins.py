"""
Reusable declarative mixins shared across models.

Kept separate from base.py so the pure DeclarativeBase stays minimal
and these are clearly optional building blocks rather than the base
itself.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column


class UUIDPrimaryKeyMixin:
    """
    UUID (v4) surrogate primary key, generated in Python rather than
    by a database function. This keeps id generation identical across
    every table, requires no Postgres extension, and avoids exposing
    sequential/guessable IDs for sensitive records (patients, their
    locations, alerts) in future API URLs.
    """

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class TimestampMixin:
    """
    created_at / updated_at for tables that represent current,
    editable state (users, patients, safe zones, alerts, ...).
    Append-only event tables (locations, ml_results, notification
    logs) intentionally do NOT use this mixin — they carry their own
    specific timestamp(s) instead (see each model's docstring).

    Both columns are timezone-aware and default to the database's
    current UTC time via func.now(); updated_at is refreshed by
    SQLAlchemy on every UPDATE it issues.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
