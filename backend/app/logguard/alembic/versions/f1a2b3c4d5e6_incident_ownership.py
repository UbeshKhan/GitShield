"""Add the Supabase owner id to incidents.

Revision ID: f1a2b3c4d5e6
Revises: d8f3a1b2c4e5
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, None] = "d8f3a1b2c4e5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("incidents", sa.Column("owner_id", sa.String(), nullable=True))
    op.create_index("ix_incidents_owner_id", "incidents", ["owner_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_incidents_owner_id", table_name="incidents")
    op.drop_column("incidents", "owner_id")
