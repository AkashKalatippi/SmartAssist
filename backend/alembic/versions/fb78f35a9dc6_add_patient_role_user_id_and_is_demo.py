"""add patient role user_id and is_demo

Revision ID: fb78f35a9dc6
Revises: d17727f8d756
Create Date: 2026-10-11 21:55:10.347331

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fb78f35a9dc6'
down_revision: Union[str, Sequence[str], None] = 'd17727f8d756'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Add 'PATIENT' value to the PostgreSQL user_role enum
    op.execute("ALTER TYPE user_role ADD VALUE IF NOT EXISTS 'PATIENT'")

    op.add_column('patients', sa.Column('user_id', sa.UUID(), nullable=True))
    op.add_column('patients', sa.Column('is_demo', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.create_unique_constraint('uq_patients_user_id', 'patients', ['user_id'])
    op.create_foreign_key('fk_patients_user_id_users', 'patients', 'users', ['user_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_patients_user_id_users', 'patients', type_='foreignkey')
    op.drop_constraint('uq_patients_user_id', 'patients', type_='unique')
    op.drop_column('patients', 'is_demo')
    op.drop_column('patients', 'user_id')
