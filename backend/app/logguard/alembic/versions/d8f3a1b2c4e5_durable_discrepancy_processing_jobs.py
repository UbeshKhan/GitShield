"""durable discrepancy processing jobs (CP-16.3.1)

Revision ID: d8f3a1b2c4e5
Revises: c7d2e9f13a04
Create Date: 2026-12-12 16:00:00.000000

Adds one new table only; no existing column, index or constraint is changed.
The table is a durable outbox for CP-15 discrepancy processing so a committed
telemetry batch always has a pending/retryable processing record.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd8f3a1b2c4e5'
down_revision: str | None = 'c7d2e9f13a04'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'pipeline_discrepancy_jobs',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('batch_id', sa.String(length=32), nullable=False),
        sa.Column('pipeline_id', sa.String(length=32), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('claimed_by', sa.String(), nullable=True),
        sa.Column('claimed_at', sa.DateTime(), nullable=True),
        sa.Column('lease_expires_at', sa.DateTime(), nullable=True),
        sa.Column('next_attempt_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['batch_id'], ['telemetry_batches.id'], ),
        sa.ForeignKeyConstraint(['pipeline_id'], ['pipelines.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('batch_id', 'pipeline_id', name='uq_pdj_batch_pipeline'),
    )
    op.create_index('ix_pdj_status_next', 'pipeline_discrepancy_jobs', ['status', 'next_attempt_at'], unique=False)
    op.create_index('ix_pdj_status_lease', 'pipeline_discrepancy_jobs', ['status', 'lease_expires_at'], unique=False)
    op.create_index('ix_pdj_pipeline_status', 'pipeline_discrepancy_jobs', ['pipeline_id', 'status'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_pdj_pipeline_status', table_name='pipeline_discrepancy_jobs')
    op.drop_index('ix_pdj_status_lease', table_name='pipeline_discrepancy_jobs')
    op.drop_index('ix_pdj_status_next', table_name='pipeline_discrepancy_jobs')
    op.drop_table('pipeline_discrepancy_jobs')
