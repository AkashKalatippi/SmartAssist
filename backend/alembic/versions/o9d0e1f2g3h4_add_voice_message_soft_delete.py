"""add voice message soft delete columns

Revision ID: o9d0e1f2g3h4
Revises: n8c9d0e1f2g3
Create Date: 2026-11-25 11:15:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "o9d0e1f2g3h4"
down_revision = "n8c9d0e1f2g3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "voice_messages",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "voice_messages",
        sa.Column(
            "deleted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_voice_messages_patient_active_created",
        "voice_messages",
        ["patient_id", "deleted_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_voice_messages_patient_active_created", table_name="voice_messages")
    op.drop_column("voice_messages", "deleted_by_user_id")
    op.drop_column("voice_messages", "deleted_at")
