"""Merge lease, trace and freshness columns (T-5.6 to T-5.16, ADR 0023)."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "jobs", sa.Column("merge_attempts", sa.Integer, nullable=False, server_default="0")
    )
    op.add_column("jobs", sa.Column("merge_lease_until", sa.DateTime(timezone=True)))
    op.add_column("jobs", sa.Column("traceparent", sa.String))
    op.create_index("ix_jobs_area_id", "jobs", ["area_id"])
    op.create_index("ix_jobs_created_at", "jobs", ["created_at"])
    op.create_index(
        "ix_jobs_unfinished",
        "jobs",
        ["created_at"],
        postgresql_where=sa.text("status IN ('queued', 'running', 'merging', 'exposure')"),
    )
    op.add_column(
        "tile_results",
        sa.Column(
            "computed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.execute("GRANT UPDATE (merge_attempts, merge_lease_until) ON jobs TO terrascan_worker")


def downgrade() -> None:
    op.drop_column("tile_results", "computed_at")
    for name in ("ix_jobs_unfinished", "ix_jobs_created_at", "ix_jobs_area_id"):
        op.drop_index(name, table_name="jobs")
    for name in ("traceparent", "merge_lease_until", "merge_attempts"):
        op.drop_column("jobs", name)
