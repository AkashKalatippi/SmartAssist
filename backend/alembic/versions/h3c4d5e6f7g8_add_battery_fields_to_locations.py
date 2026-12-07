"""add battery and heartbeat fields to locations

Revision ID: h3c4d5e6f7g8
Revises: g2b3c4d5e6f7
Create Date: 2026-11-07

Adds optional battery_level, is_charging, and is_heartbeat columns to the
locations table so the patient app can report device status alongside GPS.
These fields are purely informational tracking signals; none constitute a
medical judgment.
"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "h3c4d5e6f7g8"
down_revision = "g2b3c4d5e6f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # battery_level: 0.0–1.0 fraction; NULL means the Battery Status API
    # was unavailable on this device (we never guess or fabricate a value)
    op.add_column(
        "locations",
        sa.Column("battery_level", sa.Numeric(4, 3), nullable=True),
    )
    # is_charging: tri-state (True/False/NULL = unknown)
    op.add_column(
        "locations",
        sa.Column("is_charging", sa.Boolean(), nullable=True),
    )
    # is_heartbeat: True when the row was submitted by the 60-second heartbeat
    # (not a genuine GPS movement event). Lets the scheduler distinguish
    # "patient is stationary" from "patient stopped sending".
    op.add_column(
        "locations",
        sa.Column("is_heartbeat", sa.Boolean(), nullable=False, server_default="false"),
    )


def downgrade() -> None:
    op.drop_column("locations", "is_heartbeat")
    op.drop_column("locations", "is_charging")
    op.drop_column("locations", "battery_level")

