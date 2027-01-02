"""Add id_no and listed.

id_no: UNESCO's own number for a site, used to match records when updating.
listed: false for a site UNESCO has dropped from the list.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("world_heritages", sa.Column("id_no", sa.Integer()))
    op.create_unique_constraint("world_heritages_id_no_key", "world_heritages", ["id_no"])
    op.add_column("world_heritages", sa.Column("listed", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    op.drop_column("world_heritages", "listed")
    op.drop_column("world_heritages", "id_no")
