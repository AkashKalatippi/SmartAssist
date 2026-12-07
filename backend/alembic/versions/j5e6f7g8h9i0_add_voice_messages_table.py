"""add voice_messages table for patient and caregiver voice notes

Revision ID: j5e6f7g8h9i0
Revises: i4d5e6f7g8h9
Create Date: 2026-11-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "j5e6f7g8h9i0"
down_revision: Union[str, Sequence[str], None] = "i4d5e6f7g8h9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create enum types if not exists (Postgres-safe idempotency)
    op.execute(
        "DO $$ BEGIN "
        "CREATE TYPE voice_message_sender_role AS ENUM ('PATIENT', 'CAREGIVER'); "
        "EXCEPTION WHEN duplicate_object THEN null; END $$;"
    )
    op.execute(
        "DO $$ BEGIN "
        "CREATE TYPE voice_message_status AS ENUM ('SENT', 'DELIVERED', 'LISTENED'); "
        "EXCEPTION WHEN duplicate_object THEN null; END $$;"
    )

    op.create_table(
        "voice_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "patient_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("patients.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sender_role",
            postgresql.ENUM("PATIENT", "CAREGIVER", name="voice_message_sender_role", create_type=False),
            nullable=False,
        ),
        sa.Column(
            "sender_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("mime_type", sa.String(50), nullable=False, server_default="audio/webm"),
        sa.Column("duration_seconds", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("audio_data", sa.LargeBinary(), nullable=True),
        sa.Column("text_content", sa.Text(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM("SENT", "DELIVERED", "LISTENED", name="voice_message_status", create_type=False),
            nullable=False,
            server_default="SENT",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("listened_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_voice_messages_patient_id", "voice_messages", ["patient_id"])
    op.create_index("ix_voice_messages_status", "voice_messages", ["status"])
    op.create_index("ix_voice_messages_created_at", "voice_messages", ["created_at"])


def downgrade() -> None:
    op.drop_table("voice_messages")
    op.execute("DROP TYPE IF EXISTS voice_message_status;")
    op.execute("DROP TYPE IF EXISTS voice_message_sender_role;")
