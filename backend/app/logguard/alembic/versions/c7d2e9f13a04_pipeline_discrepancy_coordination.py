"""pipeline discrepancy coordination (CP-16.3)

Revision ID: c7d2e9f13a04
Revises: b3e8c1a5d7f2
Create Date: 2026-12-12 14:00:00.000000

Adds one new table only; no existing column, index or constraint is changed.
The table holds a per-pipeline state version so several application workers can
detect that another worker advanced the CP-15 state, and can serialize their
read-modify-write on server databases.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c7d2e9f13a04'
down_revision: Union[str, None] = 'b3e8c1a5d7f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'pipeline_discrepancy_state',
        sa.Column('pipeline_id', sa.String(length=32), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['pipeline_id'], ['pipelines.id'], ),
        sa.PrimaryKeyConstraint('pipeline_id'),
    )


def downgrade() -> None:
    op.drop_table('pipeline_discrepancy_state')
