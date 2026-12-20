"""Create the fires table (T-2.1)."""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.create_table(
        "fires",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("source", sa.String, nullable=False),
        sa.Column("source_id", sa.String, nullable=False),
        sa.Column("source_version", sa.String),
        sa.Column("cnfdb_id", sa.String),
        sa.Column("name", sa.String),
        sa.Column("year", sa.Integer, nullable=False),
        sa.Column("start_date", sa.Date),
        sa.Column("start_source", sa.String),
        sa.Column("end_date", sa.Date),
        sa.Column("end_source", sa.String),
        sa.Column("dates_disagree", sa.Boolean, nullable=False),
        sa.Column("area_ha", sa.Float, nullable=False),
        sa.Column("prescribed", sa.Boolean, nullable=False),
        sa.Column("ecozone", sa.String, nullable=False),
        sa.Column("geom", Geometry("GEOMETRY", srid=4326, spatial_index=False), nullable=False),
        sa.UniqueConstraint("source", "source_id", name="uq_fires_source"),
        sa.CheckConstraint("source IN ('nbac', 'cnfdb')", name="ck_fires_source"),
        sa.CheckConstraint("end_date >= start_date", name="ck_fires_dates"),
    )
    op.create_index("ix_fires_geom", "fires", ["geom"], postgresql_using="gist")
    op.create_index("ix_fires_year", "fires", ["year"])


def downgrade() -> None:
    op.drop_table("fires")
