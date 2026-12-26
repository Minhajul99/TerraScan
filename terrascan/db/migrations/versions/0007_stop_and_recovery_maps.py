"""Stopping a job, and a recovery map per year (ADR 0032, ADR 0033)."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

JOB = "'queued', 'running', 'merging', 'exposure', 'succeeded', 'partial', 'failed'"
TILE = "'pending', 'claimed', 'done', 'retry', 'dead'"


def _allow(job: str, tile: str) -> None:
    for table, name, values in (
        ("jobs", "ck_jobs_status", job),
        ("job_tiles", "ck_job_tiles_status", tile),
    ):
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"status IN ({values})")


def upgrade() -> None:
    _allow(f"{JOB}, 'cancelled'", f"{TILE}, 'cancelled'")
    op.create_table(
        "recovery_maps",
        sa.Column(
            "job_id",
            sa.Uuid,
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("year", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("path", sa.String, nullable=False),
    )
    op.execute("GRANT SELECT ON recovery_maps TO terrascan_api")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON recovery_maps TO terrascan_worker")
    op.execute("ALTER TABLE recovery_maps OWNER TO terrascan_migrate")


def downgrade() -> None:
    op.drop_table("recovery_maps")
    # The old version does not know a stopped job. A failed one is the closest.
    op.execute("UPDATE job_tiles SET status = 'dead' WHERE status = 'cancelled'")
    op.execute("UPDATE jobs SET status = 'failed' WHERE status = 'cancelled'")
    _allow(JOB, TILE)
