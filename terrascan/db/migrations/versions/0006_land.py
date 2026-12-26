"""The kind of land that burned (T-7.16, ADR 0031)."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tile_results", sa.Column("land_path", sa.String))
    op.add_column("results", sa.Column("forest_path", sa.String))
    op.create_table(
        "land_stats",
        sa.Column(
            "job_id",
            sa.Uuid,
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("land", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("class", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("area_km2", sa.Float, nullable=False),
        sa.Column("uncertain_km2", sa.Float, nullable=False),
        sa.CheckConstraint(
            "land IN (10, 20, 30, 40, 50, 60, 70, 90, 95, 100)", name="ck_land_stats_land"
        ),
        sa.CheckConstraint("class BETWEEN 1 AND 5", name="ck_land_stats_class"),
        sa.CheckConstraint("area_km2 >= 0 AND uncertain_km2 >= 0", name="ck_land_stats_area"),
    )
    op.execute("GRANT SELECT ON land_stats TO terrascan_api")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON land_stats TO terrascan_worker")
    op.execute("ALTER TABLE land_stats OWNER TO terrascan_migrate")


def downgrade() -> None:
    op.drop_table("land_stats")
    op.drop_column("results", "forest_path")
    op.drop_column("tile_results", "land_path")
