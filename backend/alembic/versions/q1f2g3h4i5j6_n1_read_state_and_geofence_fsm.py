"""n1_read_state_and_geofence_fsm

Revision ID: q1f2g3h4i5j6
Revises: p0e1f2g3h4i5
Create Date: 2026-11-28 22:05:00.000000
"""

from alembic import op
import sqlalchemy as sa

revision = "q1f2g3h4i5j6"
down_revision = "p0e1f2g3h4i5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # N1-B: Separate read_at from listened_at on voice_messages
    op.add_column(
        "voice_messages",
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )

    # N1-C: Persistent transition-based geofence state machine on patients
    op.add_column(
        "patients",
        sa.Column("last_geofence_state", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "patients",
        sa.Column("geofence_outside_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "patients",
        sa.Column(
            "geofence_reminder_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "patients",
        sa.Column("geofence_last_reminder_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "patients",
        sa.Column("geofence_snoozed_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("patients", "geofence_snoozed_until")
    op.drop_column("patients", "geofence_last_reminder_at")
    op.drop_column("patients", "geofence_reminder_count")
    op.drop_column("patients", "geofence_outside_since")
    op.drop_column("patients", "last_geofence_state")
    op.drop_column("voice_messages", "read_at")
