"""Create the job, cache, result and asset tables, and the database roles.

T-5.1, T-5.20, ADR 0022. Run it as an admin: it creates roles. The roles belong to the
server, not to this database, so a downgrade leaves them in place.
"""

from typing import Any

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# In creation order. Every table here is newer than fires.
TABLES = (
    "users",
    "areas",
    "model_versions",
    "jobs",
    "job_tiles",
    "composites",
    "tile_results",
    "results",
    "severity_stats",
    "severity_polygons",
    "assets_buildings",
    "assets_roads",
    "affected_assets",
    "recovery",
)

SENSORS = "sensors IN (ARRAY['s1']::varchar[], ARRAY['s2']::varchar[], ARRAY['s1','s2']::varchar[])"
TILE_ID = "tile_id ~ '^326(0[1-9]|[1-5][0-9]|60)-[0-9]{4}-[0-9]{4}$'"
CLASS = "class BETWEEN 1 AND 5"

# Several databases on one server can be migrated at once (tests do), and each finds the
# roles missing. Only the first one creates them.
CREATE_ROLES = """
DO $$
DECLARE
    role_name text;
BEGIN
    FOREACH role_name IN ARRAY ARRAY['terrascan_migrate', 'terrascan_api', 'terrascan_worker']
    LOOP
        BEGIN
            EXECUTE format('CREATE ROLE %I NOLOGIN', role_name);
        EXCEPTION WHEN duplicate_object OR unique_violation THEN
            NULL;
        END;
    END LOOP;
END $$
"""

GRANTS = (
    # Lets an admin who is not a superuser give tables to the role.
    "GRANT terrascan_migrate TO CURRENT_USER",
    "GRANT USAGE ON SCHEMA public TO terrascan_migrate, terrascan_api, terrascan_worker",
    "GRANT CREATE ON SCHEMA public TO terrascan_migrate",
    # The API reads everything, and writes what users create.
    "GRANT SELECT ON fires, users, areas, model_versions, jobs, job_tiles, composites, "
    "tile_results, results, severity_stats, severity_polygons, assets_buildings, "
    "assets_roads, affected_assets, recovery TO terrascan_api",
    "GRANT INSERT, UPDATE ON users, areas, jobs, job_tiles TO terrascan_api",
    # The worker has no rights on users and areas.
    "GRANT SELECT ON fires, jobs, assets_buildings, assets_roads, model_versions "
    "TO terrascan_worker",
    "GRANT UPDATE (status, s1_newest, s2_newest, error, finished_at) ON jobs TO terrascan_worker",
    "GRANT SELECT, UPDATE ON job_tiles TO terrascan_worker",
    "GRANT SELECT, INSERT, UPDATE ON composites, tile_results TO terrascan_worker",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON results, severity_stats, severity_polygons, "
    "affected_assets, recovery TO terrascan_worker",
)

OWNERS = (
    "ALTER TABLE alembic_version OWNER TO terrascan_migrate",
    "ALTER TABLE fires OWNER TO terrascan_migrate",
    "ALTER TABLE users OWNER TO terrascan_migrate",
    "ALTER TABLE areas OWNER TO terrascan_migrate",
    "ALTER TABLE model_versions OWNER TO terrascan_migrate",
    "ALTER TABLE jobs OWNER TO terrascan_migrate",
    "ALTER TABLE job_tiles OWNER TO terrascan_migrate",
    "ALTER TABLE composites OWNER TO terrascan_migrate",
    "ALTER TABLE tile_results OWNER TO terrascan_migrate",
    "ALTER TABLE results OWNER TO terrascan_migrate",
    "ALTER TABLE severity_stats OWNER TO terrascan_migrate",
    "ALTER TABLE severity_polygons OWNER TO terrascan_migrate",
    "ALTER TABLE assets_buildings OWNER TO terrascan_migrate",
    "ALTER TABLE assets_roads OWNER TO terrascan_migrate",
    "ALTER TABLE affected_assets OWNER TO terrascan_migrate",
    "ALTER TABLE recovery OWNER TO terrascan_migrate",
)

UNDO_RIGHTS = (
    "ALTER TABLE fires OWNER TO CURRENT_USER",
    "ALTER TABLE alembic_version OWNER TO CURRENT_USER",
    "REVOKE ALL ON fires FROM terrascan_api, terrascan_worker",
    "REVOKE ALL ON SCHEMA public FROM terrascan_migrate, terrascan_api, terrascan_worker",
)


def required(name: str, kind: Any, *args: Any, **kwargs: Any) -> sa.Column[Any]:
    return sa.Column(name, kind, *args, nullable=False, **kwargs)


def uuid_id() -> sa.Column[Any]:
    return sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def counting_id() -> sa.Column[Any]:
    return sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True)


def owner(name: str, target: str, **kwargs: Any) -> sa.Column[Any]:
    """Reference to the row this one belongs to. It is deleted together with that row."""
    return required(name, sa.Uuid, sa.ForeignKey(target, ondelete="CASCADE"), **kwargs)


def model(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.String, sa.ForeignKey("model_versions.id"))


def flag(name: str) -> sa.Column[Any]:
    return required(name, sa.Boolean, server_default=sa.text("false"))


def moment(name: str) -> sa.Column[Any]:
    return required(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def geom(kind: str) -> sa.Column[Any]:
    return required("geom", Geometry(kind, srid=4326, spatial_index=False))


def gist(table: str) -> None:
    op.create_index(f"ix_{table}_geom", table, ["geom"], postgresql_using="gist")


def create_user_tables() -> None:
    op.create_table(
        "users",
        uuid_id(),
        required("entra_oid", sa.String),
        moment("created_at"),
        sa.UniqueConstraint("entra_oid", name="uq_users_entra_oid"),
    )
    op.create_table(
        "areas",
        uuid_id(),
        owner("user_id", "users.id"),
        required("name", sa.String),
        geom("MULTIPOLYGON"),
        sa.UniqueConstraint("id", "user_id", name="uq_areas_owner"),
    )
    op.create_index("ix_areas_user_id", "areas", ["user_id"])
    gist("areas")


def create_job_tables() -> None:
    op.create_table(
        "model_versions",
        sa.Column("id", sa.String, primary_key=True),
        required("kind", sa.String),
        sa.Column("mlflow_run_id", sa.String),
        sa.Column("dvc_data_hash", sa.String),
        sa.Column("mean_iou", sa.Float),
        sa.Column("per_class_iou", JSONB),
        required("sha256", sa.String),
        flag("active"),
        sa.CheckConstraint("kind IN ('sev', 'sar')", name="ck_model_versions_kind"),
        sa.CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_model_versions_sha256"),
    )
    op.create_index(
        "uq_model_versions_active",
        "model_versions",
        ["kind"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.create_table(
        "jobs",
        uuid_id(),
        owner("user_id", "users.id"),
        sa.Column("area_id", sa.Uuid),
        required("job_type", sa.String),
        sa.Column("parent_job_id", sa.Uuid),
        geom("MULTIPOLYGON"),
        required("epsg", sa.Integer),
        required("fire_start", sa.Date),
        sa.Column("pre_start", sa.Date),
        sa.Column("pre_end", sa.Date),
        sa.Column("post_start", sa.Date),
        sa.Column("post_end", sa.Date),
        required("sensors", sa.ARRAY(sa.String)),
        flag("season_mismatch"),
        required("status", sa.String, server_default="queued"),
        model("sev_model_version"),
        model("sar_model_version"),
        required("pipeline_version", sa.String),
        sa.Column("s1_newest", sa.Date),
        sa.Column("s2_newest", sa.Date),
        sa.Column("error", sa.String),
        moment("created_at"),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("id", "user_id", name="uq_jobs_owner"),
        # The area and the parent job must belong to the same user as the job.
        sa.ForeignKeyConstraint(
            ["area_id", "user_id"],
            ["areas.id", "areas.user_id"],
            name="fk_jobs_area",
            ondelete="SET NULL (area_id)",
        ),
        sa.ForeignKeyConstraint(
            ["parent_job_id", "user_id"],
            ["jobs.id", "jobs.user_id"],
            name="fk_jobs_parent",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("job_type IN ('severity', 'recovery')", name="ck_jobs_type"),
        sa.CheckConstraint(
            "(job_type = 'recovery') = (parent_job_id IS NOT NULL)", name="ck_jobs_parent"
        ),
        sa.CheckConstraint(
            "job_type = 'recovery' OR num_nulls(pre_start, pre_end, post_start, post_end) = 0",
            name="ck_jobs_windows",
        ),
        sa.CheckConstraint("pre_end >= pre_start", name="ck_jobs_pre_window"),
        sa.CheckConstraint("post_end >= post_start", name="ck_jobs_post_window"),
        sa.CheckConstraint("epsg BETWEEN 32601 AND 32660", name="ck_jobs_epsg"),
        sa.CheckConstraint(SENSORS, name="ck_jobs_sensors"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'merging', 'exposure', "
            "'succeeded', 'partial', 'failed')",
            name="ck_jobs_status",
        ),
    )
    op.create_index("ix_jobs_user_created", "jobs", ["user_id", "created_at"])
    op.create_index("ix_jobs_parent_job_id", "jobs", ["parent_job_id"])
    gist("jobs")
    op.create_table(
        "job_tiles",
        counting_id(),
        owner("job_id", "jobs.id"),
        required("tile_id", sa.String),
        sa.Column("year", sa.Integer),
        required("status", sa.String, server_default="pending"),
        required("attempts", sa.Integer, server_default="0"),
        sa.Column("claimed_by", sa.String),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        moment("next_attempt_at"),
        sa.Column("last_error", sa.String),
        sa.UniqueConstraint(
            "job_id",
            "tile_id",
            "year",
            name="uq_job_tiles_task",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint(TILE_ID, name="ck_job_tiles_tile_id"),
        sa.CheckConstraint(
            "status IN ('pending', 'claimed', 'done', 'retry', 'dead')", name="ck_job_tiles_status"
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_job_tiles_attempts"),
        sa.CheckConstraint(
            "status <> 'claimed' OR num_nulls(claimed_by, lease_until) = 0",
            name="ck_job_tiles_lease",
        ),
    )
    op.create_index(
        "ix_job_tiles_claimable",
        "job_tiles",
        ["id"],
        postgresql_where=sa.text("status IN ('pending', 'retry')"),
    )
    op.create_index(
        "ix_job_tiles_lease",
        "job_tiles",
        ["lease_until"],
        postgresql_where=sa.text("status = 'claimed'"),
    )


def create_cache_tables() -> None:
    op.create_table(
        "composites",
        counting_id(),
        required("tile_id", sa.String),
        required("sensor", sa.String),
        required("window_start", sa.Date),
        required("window_end", sa.Date),
        sa.Column("orbit", sa.Integer),
        required("pipeline_version", sa.String),
        required("path", sa.String),
        sa.Column("obs_count_mean", sa.Float),
        flag("mixed_geometry"),
        sa.Column("newest", sa.Date),
        sa.UniqueConstraint(
            "tile_id",
            "sensor",
            "window_start",
            "window_end",
            "orbit",
            "pipeline_version",
            name="uq_composites_key",
            postgresql_nulls_not_distinct=True,
        ),
        sa.UniqueConstraint("path", name="uq_composites_path"),
        sa.CheckConstraint(TILE_ID, name="ck_composites_tile_id"),
        sa.CheckConstraint("sensor IN ('s1', 's2')", name="ck_composites_sensor"),
        sa.CheckConstraint("window_end >= window_start", name="ck_composites_window"),
        sa.CheckConstraint("orbit BETWEEN 1 AND 175", name="ck_composites_orbit"),
        sa.CheckConstraint(
            "mixed_geometry = (sensor = 's1' AND orbit IS NULL) "
            "AND (sensor = 's1' OR orbit IS NULL)",
            name="ck_composites_geometry",
        ),
    )
    op.create_table(
        "tile_results",
        counting_id(),
        required("tile_id", sa.String),
        required("pre_start", sa.Date),
        required("pre_end", sa.Date),
        required("post_start", sa.Date),
        required("post_end", sa.Date),
        required("sensors", sa.ARRAY(sa.String)),
        model("sev_model_version"),
        model("sar_model_version"),
        required("pipeline_version", sa.String),
        sa.Column("severity_path", sa.String),
        sa.Column("radar_path", sa.String),
        required("best_path", sa.String),
        required("source_path", sa.String),
        flag("pre_fallback"),
        flag("mixed_geometry"),
        sa.Column("s1_newest", sa.Date),
        sa.Column("s2_newest", sa.Date),
        sa.UniqueConstraint(
            "tile_id",
            "pre_start",
            "pre_end",
            "post_start",
            "post_end",
            "sensors",
            "sev_model_version",
            "sar_model_version",
            "pipeline_version",
            name="uq_tile_results_key",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint(TILE_ID, name="ck_tile_results_tile_id"),
        sa.CheckConstraint(SENSORS, name="ck_tile_results_sensors"),
        sa.CheckConstraint("pre_end >= pre_start", name="ck_tile_results_pre_window"),
        sa.CheckConstraint("post_end >= post_start", name="ck_tile_results_post_window"),
    )


def create_result_tables() -> None:
    op.create_table(
        "results",
        owner("job_id", "jobs.id", primary_key=True),
        sa.Column("severity_path", sa.String),
        sa.Column("radar_path", sa.String),
        required("best_path", sa.String),
        required("source_path", sa.String),
    )
    op.create_table(
        "severity_stats",
        owner("job_id", "jobs.id", primary_key=True),
        required("class", sa.Integer, primary_key=True, autoincrement=False),
        required("area_km2", sa.Float),
        required("uncertain_km2", sa.Float),
        sa.CheckConstraint(CLASS, name="ck_severity_stats_class"),
        sa.CheckConstraint("area_km2 >= 0 AND uncertain_km2 >= 0", name="ck_severity_stats_area"),
    )
    op.create_table(
        "severity_polygons",
        counting_id(),
        owner("job_id", "jobs.id"),
        required("class", sa.Integer),
        geom("POLYGON"),
        sa.CheckConstraint(CLASS, name="ck_severity_polygons_class"),
    )
    op.create_index("ix_severity_polygons_job_id", "severity_polygons", ["job_id"])
    gist("severity_polygons")


def create_asset_tables() -> None:
    op.create_table(
        "assets_buildings",
        counting_id(),
        required("source", sa.String),
        required("source_id", sa.String),
        required("source_date", sa.Date),
        geom("MULTIPOLYGON"),
        sa.UniqueConstraint("source", "source_id", name="uq_assets_buildings_source"),
        sa.CheckConstraint("source IN ('osm', 'msft')", name="ck_assets_buildings_source"),
    )
    gist("assets_buildings")
    op.create_table(
        "assets_roads",
        counting_id(),
        required("osm_id", sa.BigInteger),
        required("highway", sa.String),
        required("source_date", sa.Date),
        geom("LINESTRING"),
        sa.UniqueConstraint("osm_id", name="uq_assets_roads_osm_id"),
    )
    gist("assets_roads")
    op.create_table(
        "affected_assets",
        owner("job_id", "jobs.id", primary_key=True),
        required("asset_type", sa.String, primary_key=True),
        required("asset_id", sa.BigInteger, primary_key=True, autoincrement=False),
        required("class", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("length_km", sa.Float),
        geom("GEOMETRY"),
        sa.CheckConstraint("asset_type IN ('building', 'road')", name="ck_affected_assets_type"),
        sa.CheckConstraint(CLASS, name="ck_affected_assets_class"),
        sa.CheckConstraint(
            "(asset_type = 'road') = (length_km IS NOT NULL)", name="ck_affected_assets_length"
        ),
    )
    gist("affected_assets")
    op.create_table(
        "recovery",
        owner("job_id", "jobs.id", primary_key=True),
        required("year", sa.Integer, primary_key=True, autoincrement=False),
        required("class", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("ndvi_mean", sa.Float),
        sa.Column("nbr_mean", sa.Float),
        sa.Column("control_nbr_mean", sa.Float),
        required("valid_fraction", sa.Float),
        sa.CheckConstraint(CLASS, name="ck_recovery_class"),
        sa.CheckConstraint("valid_fraction BETWEEN 0 AND 1", name="ck_recovery_valid_fraction"),
    )


def upgrade() -> None:
    create_user_tables()
    create_job_tables()
    create_cache_tables()
    create_result_tables()
    create_asset_tables()
    op.execute(CREATE_ROLES)
    for statement in (*GRANTS, *OWNERS):
        op.execute(statement)


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    for statement in UNDO_RIGHTS:
        op.execute(statement)
