"""add b2 sharing and approaching boundary settings to patients

Revision ID: m7b8c9d0e1f2
Revises: k6f7g8h9i0j1
Create Date: 2026-11-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "m7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "k6f7g8h9i0j1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "patients",
        sa.Column(
            "can_patient_pause_sharing",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "patients",
        sa.Column(
            "approaching_boundary_ratio",
            sa.Float(),
            nullable=False,
            server_default="0.85",
        ),
    )


def downgrade() -> None:
    op.drop_column("patients", "approaching_boundary_ratio")
    op.drop_column("patients", "can_patient_pause_sharing")
