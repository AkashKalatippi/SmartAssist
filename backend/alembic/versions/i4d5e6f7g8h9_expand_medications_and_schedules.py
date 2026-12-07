"""expand medications and medication_schedules for proper schedules and validity

Revision ID: i4d5e6f7g8h9
Revises: h3c4d5e6f7g8
Create Date: 2026-11-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "i4d5e6f7g8h9"
down_revision: Union[str, Sequence[str], None] = "h3c4d5e6f7g8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Expand medications table
    op.add_column("medications", sa.Column("form", sa.String(50), nullable=False, server_default="tablet"))
    op.add_column("medications", sa.Column("instructions", sa.Text(), nullable=True))
    op.add_column("medications", sa.Column("reminder_window_minutes", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("medications", sa.Column("max_snoozes", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("medications", sa.Column("snooze_duration_minutes", sa.Integer(), nullable=False, server_default="10"))
    op.add_column("medications", sa.Column("status", sa.String(20), nullable=False, server_default="active"))

    # 2. Expand medication_schedules table
    op.add_column("medication_schedules", sa.Column("days_of_week", sa.String(100), nullable=False, server_default="ALL"))
    op.add_column("medication_schedules", sa.Column("start_date", sa.Date(), nullable=False, server_default=sa.text("CURRENT_DATE")))
    op.add_column("medication_schedules", sa.Column("end_date", sa.Date(), nullable=True))
    op.add_column("medication_schedules", sa.Column("duration_days", sa.Integer(), nullable=True))
    op.add_column("medication_schedules", sa.Column("timezone", sa.String(50), nullable=False, server_default="UTC"))
    op.add_column("medication_schedules", sa.Column("status", sa.String(20), nullable=False, server_default="active"))


def downgrade() -> None:
    op.drop_column("medication_schedules", "status")
    op.drop_column("medication_schedules", "timezone")
    op.drop_column("medication_schedules", "duration_days")
    op.drop_column("medication_schedules", "end_date")
    op.drop_column("medication_schedules", "start_date")
    op.drop_column("medication_schedules", "days_of_week")

    op.drop_column("medications", "status")
    op.drop_column("medications", "snooze_duration_minutes")
    op.drop_column("medications", "max_snoozes")
    op.drop_column("medications", "reminder_window_minutes")
    op.drop_column("medications", "instructions")
    op.drop_column("medications", "form")

