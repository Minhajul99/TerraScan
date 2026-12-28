"""Deleting an account (ADR 0043)."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "removed_jobs",
        sa.Column("job_id", sa.Uuid, primary_key=True),  # the job itself is gone
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("files_removed", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.execute("GRANT SELECT, INSERT ON removed_jobs TO terrascan_api")
    op.execute("GRANT SELECT, UPDATE, DELETE ON removed_jobs TO terrascan_worker")
    op.execute("ALTER TABLE removed_jobs OWNER TO terrascan_migrate")
    # The foreign keys delete the rest, with the rights of the owner of the tables.
    op.execute("GRANT DELETE ON users TO terrascan_api")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON users FROM terrascan_api")
    op.drop_table("removed_jobs")
