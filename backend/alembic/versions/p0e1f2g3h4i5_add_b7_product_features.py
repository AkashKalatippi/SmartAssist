"""add b7 product feature tables and columns

Revision ID: p0e1f2g3h4i5
Revises: o9d0e1f2g3h4
Create Date: 2026-11-25 12:10:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "p0e1f2g3h4i5"
down_revision = "o9d0e1f2g3h4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("patients", sa.Column("curfew_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("patients", sa.Column("curfew_start_time", sa.String(length=5), nullable=False, server_default="22:00"))
    op.add_column("patients", sa.Column("curfew_end_time", sa.String(length=5), nullable=False, server_default="06:00"))
    op.add_column("patients", sa.Column("curfew_timezone", sa.String(length=64), nullable=False, server_default="UTC"))

    op.add_column("safe_zones", sa.Column("schedule_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("safe_zones", sa.Column("active_start_time", sa.String(length=5), nullable=True))
    op.add_column("safe_zones", sa.Column("active_end_time", sa.String(length=5), nullable=True))
    op.add_column("safe_zones", sa.Column("active_days", sa.String(length=64), nullable=True))

    op.add_column("patient_caregivers", sa.Column("role", sa.String(length=20), nullable=False, server_default="OWNER"))

    op.create_table(
        "live_share_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_live_share_links_patient", "live_share_links", ["patient_id", "expires_at"])

    op.create_table(
        "location_ping_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("fulfilled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_location_ping_patient_status", "location_ping_requests", ["patient_id", "status"])

    op.create_table(
        "check_ins",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("prompt_message", sa.String(length=255), nullable=False, server_default="Are you OK?"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("response_note", sa.String(length=500), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_check_ins_patient_status", "check_ins", ["patient_id", "status", "created_at"])

    op.create_table(
        "patient_id_cards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("public_display_name", sa.String(length=120), nullable=False),
        sa.Column("ice_contact_name", sa.String(length=150), nullable=True),
        sa.Column("ice_contact_phone", sa.String(length=30), nullable=True),
        sa.Column("helpful_notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_patient_id_cards_patient_active", "patient_id_cards", ["patient_id", "is_active"])

    op.create_table(
        "appointments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("location_name", sa.String(length=255), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("remind_minutes_before", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="SCHEDULED"),
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_appointments_patient_sched", "appointments", ["patient_id", "scheduled_at"])

    op.create_table(
        "caregiver_invitations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("patient_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invited_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invitee_email", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="VIEWER"),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_caregiver_invitations_patient", "caregiver_invitations", ["patient_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_caregiver_invitations_patient", table_name="caregiver_invitations")
    op.drop_table("caregiver_invitations")
    op.drop_index("ix_appointments_patient_sched", table_name="appointments")
    op.drop_table("appointments")
    op.drop_index("ix_patient_id_cards_patient_active", table_name="patient_id_cards")
    op.drop_table("patient_id_cards")
    op.drop_index("ix_check_ins_patient_status", table_name="check_ins")
    op.drop_table("check_ins")
    op.drop_index("ix_location_ping_patient_status", table_name="location_ping_requests")
    op.drop_table("location_ping_requests")
    op.drop_index("ix_live_share_links_patient", table_name="live_share_links")
    op.drop_table("live_share_links")

    op.drop_column("patient_caregivers", "role")

    op.drop_column("safe_zones", "active_days")
    op.drop_column("safe_zones", "active_end_time")
    op.drop_column("safe_zones", "active_start_time")
    op.drop_column("safe_zones", "schedule_enabled")

    op.drop_column("patients", "curfew_timezone")
    op.drop_column("patients", "curfew_end_time")
    op.drop_column("patients", "curfew_start_time")
    op.drop_column("patients", "curfew_enabled")
