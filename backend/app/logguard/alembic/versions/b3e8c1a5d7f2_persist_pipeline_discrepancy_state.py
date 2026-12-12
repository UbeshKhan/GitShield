"""persist pipeline discrepancy state (CP-16.2)

Revision ID: b3e8c1a5d7f2
Revises: 94b16d4e514d
Create Date: 2026-12-12 12:00:00.000000

Adds two new tables only; no existing column, index or constraint is changed.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

# revision identifiers, used by Alembic.
revision: str = 'b3e8c1a5d7f2'
down_revision: Union[str, None] = '94b16d4e514d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'pipeline_discrepancy_windows',
        sa.Column('id', sa.String(length=32), nullable=False),
        sa.Column('pipeline_id', sa.String(length=32), nullable=False),
        sa.Column('source_id', sa.String(), nullable=False),
        sa.Column('window_start', sa.DateTime(), nullable=False),
        sa.Column('window_end', sa.DateTime(), nullable=False),
        sa.Column('counts', sqlite.JSON(), nullable=False),
        sa.Column('received_at', sa.DateTime(), nullable=True),
        sa.Column('is_final', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['pipeline_id'], ['pipelines.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'pipeline_id', 'source_id', 'window_start', name='uq_pdw_window'
        ),
    )
    op.create_index(
        'ix_pdw_source',
        'pipeline_discrepancy_windows',
        ['pipeline_id', 'source_id', 'window_start'],
        unique=False,
    )

    op.create_table(
        'pipeline_discrepancy_incidents',
        sa.Column('dedup_key', sa.String(), nullable=False),
        sa.Column('pipeline_id', sa.String(length=32), nullable=False),
        sa.Column('source_id', sa.String(), nullable=False),
        sa.Column('incident_id', sa.String(length=32), nullable=False),
        sa.Column('incident_row_id', sa.String(length=32), nullable=True),
        sa.Column('from_stage', sa.String(), nullable=False),
        sa.Column('to_stage', sa.String(), nullable=False),
        sa.Column('first_discrepancy_stage', sa.String(), nullable=False),
        sa.Column('state', sa.String(), nullable=False),
        sa.Column('priority', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('recovery_status', sa.String(), nullable=False),
        sa.Column('detected_at', sa.DateTime(), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(), nullable=False),
        sa.Column('recovered_at', sa.DateTime(), nullable=True),
        sa.Column('occurrence_count', sa.Integer(), nullable=False),
        sa.Column('peak_discrepancy_pct', sa.Float(), nullable=False),
        sa.Column('missing_total', sa.Integer(), nullable=False),
        sa.Column('expected_total', sa.Integer(), nullable=False),
        sa.Column('persistent', sa.Boolean(), nullable=False),
        sa.Column('sudden', sa.Boolean(), nullable=False),
        sa.Column('location_certain', sa.Boolean(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('dedup_key'),
    )
    op.create_index(
        'ix_pdi_status', 'pipeline_discrepancy_incidents', ['status'], unique=False
    )
    op.create_index(
        'ix_pipeline_discrepancy_incidents_last_seen_at',
        'pipeline_discrepancy_incidents',
        ['last_seen_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        'ix_pipeline_discrepancy_incidents_last_seen_at',
        table_name='pipeline_discrepancy_incidents',
    )
    op.drop_index('ix_pdi_status', table_name='pipeline_discrepancy_incidents')
    op.drop_table('pipeline_discrepancy_incidents')
    op.drop_index('ix_pdw_source', table_name='pipeline_discrepancy_windows')
    op.drop_table('pipeline_discrepancy_windows')
