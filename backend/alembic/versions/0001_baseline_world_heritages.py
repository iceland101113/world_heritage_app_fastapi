"""Baseline: world_heritages as created by Rails (db/schema.rb version 2024_01_27_135209).

New database:      alembic upgrade head   (creates the table)
Existing database: alembic stamp head     (table already there; records the baseline only)

Revision ID: 0001
Revises:
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "world_heritages",
        sa.Column("id", sa.BigInteger(), primary_key=True),  # bigserial, like Rails
        sa.Column("unique_number", sa.Integer()),
        sa.Column("name_en", sa.String()),
        sa.Column("name_fr", sa.String()),
        sa.Column("short_description_en", sa.String()),
        sa.Column("short_description_fr", sa.String()),
        sa.Column("justification_en", sa.String()),
        sa.Column("justification_fr", sa.String()),
        sa.Column("date_inscribed", sa.Integer()),
        sa.Column("secondary_dates", sa.Integer()),
        sa.Column("danger", sa.Integer()),
        sa.Column("longitude", sa.Numeric(10, 7)),
        sa.Column("latitude", sa.Numeric(10, 7)),
        sa.Column("area_hectares", sa.Numeric(12, 2)),
        sa.Column("criteria_txt", sa.String()),
        sa.Column("category", sa.String()),
        sa.Column("states_name_en", sa.String()),
        sa.Column("states_name_fr", sa.String()),
        sa.Column("region_en", sa.String()),
        sa.Column("region_fr", sa.String()),
        sa.Column("created_at", postgresql.TIMESTAMP(precision=6), nullable=False),
        sa.Column("updated_at", postgresql.TIMESTAMP(precision=6), nullable=False),
        sa.Column("name_zh", sa.String()),
        sa.Column("states_name_zh", sa.String()),
        sa.Column("short_description_zh", sa.String()),
        sa.Column("region_zh", sa.String()),
    )


def downgrade() -> None:
    op.drop_table("world_heritages")
