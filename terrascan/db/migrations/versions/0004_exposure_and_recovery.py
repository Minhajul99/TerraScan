"""Columns for the exposure step and recovery tasks (T-6.1 to T-6.7, ADR 0024)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("results", sa.Column("exposure", sa.String))
    op.add_column("results", sa.Column("osm_date", sa.Date))
    op.add_column("results", sa.Column("msft_date", sa.Date))
    op.create_check_constraint(
        "ck_results_exposure",
        "results",
        "exposure IN ('available', 'outside_region', 'no_assets', 'failed')",
    )
    op.add_column("affected_assets", sa.Column("source", sa.String, nullable=False))
    op.create_check_constraint(
        "ck_affected_assets_source", "affected_assets", "source IN ('osm', 'msft')"
    )
    op.add_column("job_tiles", sa.Column("stats", JSONB))


def downgrade() -> None:
    op.drop_column("job_tiles", "stats")
    op.drop_column("affected_assets", "source")
    for name in ("msft_date", "osm_date", "exposure"):
        op.drop_column("results", name)
