"""add CRITICAL to alert_severity enum

Revision ID: e4a1b2c3d4f5
Revises: fb78f35a9dc6
Create Date: 2026-10-31
"""
from typing import Sequence, Union

from alembic import op

revision: str = "e4a1b2c3d4f5"
down_revision: Union[str, Sequence[str], None] = "fb78f35a9dc6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add 'CRITICAL' to the PostgreSQL alert_severity enum
    op.execute("ALTER TYPE alert_severity ADD VALUE IF NOT EXISTS 'CRITICAL'")
    # Add 'WEB_PUSH' to the PostgreSQL notification_channel enum
    op.execute("ALTER TYPE notification_channel ADD VALUE IF NOT EXISTS 'WEB_PUSH'")


def downgrade() -> None:
    # PostgreSQL does not support removing values from an existing enum type without recreating it.
    pass
