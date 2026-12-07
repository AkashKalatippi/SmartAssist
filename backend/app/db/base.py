"""
SQLAlchemy declarative base.

All future ORM models (Phase 3+) will inherit from `Base`. Kept in
its own module so `alembic/env.py` can import model metadata without
also importing the engine/session machinery.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
