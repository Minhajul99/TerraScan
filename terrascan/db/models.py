"""Database tables (spec §11). Change them together with an Alembic migration."""

import uuid
from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Sensors are always stored in this order, so equal choices give equal cache keys.
_SENSORS = (
    "sensors IN (ARRAY['s1']::varchar[], ARRAY['s2']::varchar[], ARRAY['s1','s2']::varchar[])"
)
# The tile ID pattern of terrascan/grid/tiling.py.
_TILE_ID = "tile_id ~ '^326(0[1-9]|[1-5][0-9]|60)-[0-9]{4}-[0-9]{4}$'"
# Severity classes (spec §6.3), and 5 = burned, severity unknown (spec §7.5).
_CLASS = "class BETWEEN 1 AND 5"


class Base(DeclarativeBase):
    """Base class of every table."""

    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads it as a class attribute
        datetime: DateTime(timezone=True),
        list[str]: ARRAY(String),
        dict[str, float]: JSONB,
    }


def _uuid_id() -> Mapped[uuid.UUID]:
    """Random id, for everything a user can ask for by id."""
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


def _counting_id() -> Mapped[int]:
    return mapped_column(BigInteger, Identity(always=True), primary_key=True)


def _job_id(primary_key: bool = False) -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=primary_key)


def _geom(kind: str) -> Mapped[Any]:
    """Longitude and latitude. Every table adds its own GiST index."""
    return mapped_column(Geometry(kind, srid=4326, spatial_index=False), nullable=False)


class Fire(Base):
    """A known fire. NBAC fires are polygons, CNFDB-only fires are points (ADR 0016)."""

    __tablename__ = "fires"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_fires_source"),
        CheckConstraint("source IN ('nbac', 'cnfdb')", name="ck_fires_source"),
        CheckConstraint("end_date >= start_date", name="ck_fires_dates"),
        Index("ix_fires_geom", "geom", postgresql_using="gist"),
        Index("ix_fires_year", "year"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source: Mapped[str]
    source_id: Mapped[str]
    source_version: Mapped[str | None]
    cnfdb_id: Mapped[str | None]
    name: Mapped[str | None]
    year: Mapped[int]
    start_date: Mapped[date | None]
    start_source: Mapped[str | None]
    end_date: Mapped[date | None]
    end_source: Mapped[str | None]
    dates_disagree: Mapped[bool]
    area_ha: Mapped[float]
    prescribed: Mapped[bool]
    ecozone: Mapped[str]
    geom: Mapped[Any] = mapped_column(Geometry("GEOMETRY", srid=4326, spatial_index=False))


class User(Base):
    """A person who signed in. No name or email address is stored."""

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("entra_oid", name="uq_users_entra_oid"),)

    id: Mapped[uuid.UUID] = _uuid_id()
    entra_oid: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserDetails(Base):
    """What a user added to their profile (ADR 0037). Personal, so only for the user."""

    __tablename__ = "user_details"
    __table_args__ = (
        CheckConstraint("birthday >= '1900-01-01'", name="ck_user_details_birthday"),
        CheckConstraint("length(phone) BETWEEN 5 AND 25", name="ck_user_details_phone"),
        CheckConstraint("length(picture) <= 100000", name="ck_user_details_picture"),
        CheckConstraint("length(city) BETWEEN 1 AND 128", name="ck_user_details_city"),
        CheckConstraint("length(state) BETWEEN 1 AND 128", name="ck_user_details_state"),
        CheckConstraint("length(country) BETWEEN 1 AND 128", name="ck_user_details_country"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    birthday: Mapped[date | None]
    phone: Mapped[str | None]
    picture: Mapped[bytes | None]  # a small JPEG
    city: Mapped[str | None]
    state: Mapped[str | None]  # or province
    country: Mapped[str | None]


class Area(Base):
    """An area that a user saved."""

    __tablename__ = "areas"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_areas_owner"),  # for the key in jobs
        Index("ix_areas_user_id", "user_id"),
        Index("ix_areas_geom", "geom", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = _uuid_id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]
    geom: Mapped[Any] = _geom("MULTIPOLYGON")


class ModelVersion(Base):
    """A registered model. Its id is the version name, such as sev-r34-1.0.0."""

    __tablename__ = "model_versions"
    __table_args__ = (
        CheckConstraint("kind IN ('sev', 'sar')", name="ck_model_versions_kind"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="ck_model_versions_sha256"),
        CheckConstraint(
            "weights_sha256 ~ '^[0-9a-f]{64}$'", name="ck_model_versions_weights_sha256"
        ),
        Index("uq_model_versions_active", "kind", unique=True, postgresql_where=text("active")),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    mlflow_run_id: Mapped[str | None]
    dvc_data_hash: Mapped[str | None]
    mean_iou: Mapped[float | None]
    per_class_iou: Mapped[dict[str, float] | None]
    sha256: Mapped[str]  # of the ONNX file
    weights_sha256: Mapped[str | None]  # of the PyTorch weights, for Grad-CAM (spec §7.7)
    active: Mapped[bool] = mapped_column(server_default=text("false"))


class Job(Base):
    """A severity job, or a recovery job that follows one (spec §10.2)."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_jobs_owner"),
        # The area and the parent job must belong to the same user as the job.
        ForeignKeyConstraint(
            ["area_id", "user_id"],
            ["areas.id", "areas.user_id"],
            name="fk_jobs_area",
            ondelete="SET NULL (area_id)",
        ),
        ForeignKeyConstraint(
            ["parent_job_id", "user_id"],
            ["jobs.id", "jobs.user_id"],
            name="fk_jobs_parent",
            ondelete="CASCADE",
        ),
        CheckConstraint("job_type IN ('severity', 'recovery')", name="ck_jobs_type"),
        CheckConstraint(
            "(job_type = 'recovery') = (parent_job_id IS NOT NULL)", name="ck_jobs_parent"
        ),
        CheckConstraint(
            "job_type = 'recovery' OR num_nulls(pre_start, pre_end, post_start, post_end) = 0",
            name="ck_jobs_windows",
        ),
        CheckConstraint("pre_end >= pre_start", name="ck_jobs_pre_window"),
        CheckConstraint("post_end >= post_start", name="ck_jobs_post_window"),
        CheckConstraint("epsg BETWEEN 32601 AND 32660", name="ck_jobs_epsg"),
        CheckConstraint(_SENSORS, name="ck_jobs_sensors"),
        CheckConstraint(
            "status IN ('queued', 'running', 'merging', 'exposure', "
            "'succeeded', 'partial', 'failed', 'cancelled')",
            name="ck_jobs_status",
        ),
        Index("ix_jobs_user_created", "user_id", "created_at"),
        Index("ix_jobs_parent_job_id", "parent_job_id"),
        Index("ix_jobs_area_id", "area_id"),
        Index("ix_jobs_created_at", "created_at"),
        Index(
            "ix_jobs_unfinished",
            "created_at",
            postgresql_where=text("status IN ('queued', 'running', 'merging', 'exposure')"),
        ),
        Index("ix_jobs_geom", "geom", postgresql_using="gist"),
    )

    id: Mapped[uuid.UUID] = _uuid_id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    area_id: Mapped[uuid.UUID | None]
    job_type: Mapped[str]
    parent_job_id: Mapped[uuid.UUID | None]
    geom: Mapped[Any] = _geom("MULTIPOLYGON")
    epsg: Mapped[int]
    fire_start: Mapped[date]
    pre_start: Mapped[date | None]
    pre_end: Mapped[date | None]
    post_start: Mapped[date | None]
    post_end: Mapped[date | None]
    sensors: Mapped[list[str]]
    season_mismatch: Mapped[bool] = mapped_column(server_default=text("false"))
    status: Mapped[str] = mapped_column(server_default="queued")
    sev_model_version: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id"))
    sar_model_version: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id"))
    pipeline_version: Mapped[str]
    s1_newest: Mapped[date | None]
    s2_newest: Mapped[date | None]
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
    # The merge is a task too, with its own lease and attempts (ADR 0023).
    merge_attempts: Mapped[int] = mapped_column(server_default="0")
    merge_lease_until: Mapped[datetime | None]
    traceparent: Mapped[str | None]  # the OpenTelemetry trace that started the job


class JobTile(Base):
    """One task in the queue: a tile, or a tile and year for recovery (spec §10.3).

    Ids count up, so claiming in id order serves the oldest job first (ADR 0022).
    """

    __tablename__ = "job_tiles"
    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "tile_id",
            "year",
            name="uq_job_tiles_task",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(_TILE_ID, name="ck_job_tiles_tile_id"),
        CheckConstraint(
            "status IN ('pending', 'claimed', 'done', 'retry', 'dead', 'cancelled')",
            name="ck_job_tiles_status",
        ),
        CheckConstraint("attempts >= 0", name="ck_job_tiles_attempts"),
        CheckConstraint(
            "status <> 'claimed' OR num_nulls(claimed_by, lease_until) = 0",
            name="ck_job_tiles_lease",
        ),
        Index(
            "ix_job_tiles_claimable",
            "id",
            postgresql_where=text("status IN ('pending', 'retry')"),
        ),
        Index("ix_job_tiles_lease", "lease_until", postgresql_where=text("status = 'claimed'")),
    )

    id: Mapped[int] = _counting_id()
    job_id: Mapped[uuid.UUID] = _job_id()
    tile_id: Mapped[str]
    year: Mapped[int | None]
    status: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    claimed_by: Mapped[str | None]
    lease_until: Mapped[datetime | None]
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_error: Mapped[str | None]
    # Recovery only: sums over the pixels of this tile (terrascan/recovery/tile.py).
    stats: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class RemovedJob(Base):
    """A job of a deleted account, until the worker has removed its files (ADR 0043).

    It says nothing about the user. The row stays for a day, because the job still counts
    towards the limit of all users together.
    """

    __tablename__ = "removed_jobs"

    job_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # the job itself is gone
    created_at: Mapped[datetime]  # of the job
    files_removed: Mapped[bool] = mapped_column(server_default=text("false"))


class Composite(Base):
    """Cached composite of one tile, sensor and window (spec §10.4).

    orbit is the Sentinel-1 relative orbit. It is empty for Sentinel-2, and for
    Sentinel-1 when all orbits were used (mixed_geometry).
    """

    __tablename__ = "composites"
    __table_args__ = (
        UniqueConstraint(
            "tile_id",
            "sensor",
            "window_start",
            "window_end",
            "orbit",
            "pipeline_version",
            name="uq_composites_key",
            postgresql_nulls_not_distinct=True,
        ),
        UniqueConstraint("path", name="uq_composites_path"),
        CheckConstraint(_TILE_ID, name="ck_composites_tile_id"),
        CheckConstraint("sensor IN ('s1', 's2')", name="ck_composites_sensor"),
        CheckConstraint("window_end >= window_start", name="ck_composites_window"),
        CheckConstraint("orbit BETWEEN 1 AND 175", name="ck_composites_orbit"),
        CheckConstraint(
            "mixed_geometry = (sensor = 's1' AND orbit IS NULL) "
            "AND (sensor = 's1' OR orbit IS NULL)",
            name="ck_composites_geometry",
        ),
    )

    id: Mapped[int] = _counting_id()
    tile_id: Mapped[str]
    sensor: Mapped[str]
    window_start: Mapped[date]
    window_end: Mapped[date]
    orbit: Mapped[int | None]
    pipeline_version: Mapped[str]
    path: Mapped[str]
    obs_count_mean: Mapped[float | None]
    mixed_geometry: Mapped[bool] = mapped_column(server_default=text("false"))
    newest: Mapped[date | None]


class TileResult(Base):
    """Cached result of one tile (spec §10.4)."""

    __tablename__ = "tile_results"
    __table_args__ = (
        UniqueConstraint(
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
        CheckConstraint(_TILE_ID, name="ck_tile_results_tile_id"),
        CheckConstraint(_SENSORS, name="ck_tile_results_sensors"),
        CheckConstraint("pre_end >= pre_start", name="ck_tile_results_pre_window"),
        CheckConstraint("post_end >= post_start", name="ck_tile_results_post_window"),
    )

    id: Mapped[int] = _counting_id()
    tile_id: Mapped[str]
    pre_start: Mapped[date]
    pre_end: Mapped[date]
    post_start: Mapped[date]
    post_end: Mapped[date]
    sensors: Mapped[list[str]]
    sev_model_version: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id"))
    sar_model_version: Mapped[str | None] = mapped_column(ForeignKey("model_versions.id"))
    pipeline_version: Mapped[str]
    severity_path: Mapped[str | None]
    radar_path: Mapped[str | None]
    best_path: Mapped[str]
    source_path: Mapped[str]
    before_path: Mapped[str | None]  # true colour, only with the optical sensor
    after_path: Mapped[str | None]
    land_path: Mapped[str | None]  # WorldCover classes (ADR 0031)
    pre_fallback: Mapped[bool] = mapped_column(server_default=text("false"))
    mixed_geometry: Mapped[bool] = mapped_column(server_default=text("false"))
    s1_newest: Mapped[date | None]
    s2_newest: Mapped[date | None]
    # A new job reuses the row only if it was computed 5 days after the post window (ADR 0023).
    computed_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Result(Base):
    """Merged rasters of a job (spec §10.5)."""

    __tablename__ = "results"
    __table_args__ = (
        CheckConstraint(
            "exposure IN ('available', 'outside_region', 'no_assets', 'failed')",
            name="ck_results_exposure",
        ),
    )

    job_id: Mapped[uuid.UUID] = _job_id(primary_key=True)
    severity_path: Mapped[str | None]
    radar_path: Mapped[str | None]
    best_path: Mapped[str]
    source_path: Mapped[str]
    before_path: Mapped[str | None]  # true colour, only with the optical sensor
    after_path: Mapped[str | None]
    forest_path: Mapped[str | None]  # best available, only where there are trees (ADR 0031)
    exposure: Mapped[str | None]  # empty until the exposure step is over
    osm_date: Mapped[date | None]  # the data that the exposure step used
    msft_date: Mapped[date | None]


class SeverityStat(Base):
    """Area per class of a job. Uncertain pixels are counted apart (spec §10.5)."""

    __tablename__ = "severity_stats"
    __table_args__ = (
        CheckConstraint(_CLASS, name="ck_severity_stats_class"),
        CheckConstraint("area_km2 >= 0 AND uncertain_km2 >= 0", name="ck_severity_stats_area"),
    )

    job_id: Mapped[uuid.UUID] = _job_id(primary_key=True)
    severity_class: Mapped[int] = mapped_column("class", primary_key=True, autoincrement=False)
    area_km2: Mapped[float]
    uncertain_km2: Mapped[float]


class LandStat(Base):
    """Area per kind of land and class of a job (ADR 0031). Only pairs that occur."""

    __tablename__ = "land_stats"
    __table_args__ = (
        CheckConstraint(
            "land IN (10, 20, 30, 40, 50, 60, 70, 90, 95, 100)", name="ck_land_stats_land"
        ),
        CheckConstraint(_CLASS, name="ck_land_stats_class"),
        CheckConstraint("area_km2 >= 0 AND uncertain_km2 >= 0", name="ck_land_stats_area"),
    )

    job_id: Mapped[uuid.UUID] = _job_id(primary_key=True)
    land: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)  # WorldCover class
    severity_class: Mapped[int] = mapped_column("class", primary_key=True, autoincrement=False)
    area_km2: Mapped[float]
    uncertain_km2: Mapped[float]


class SeverityPolygon(Base):
    """Best-available layer of a job as polygons (spec §8.2)."""

    __tablename__ = "severity_polygons"
    __table_args__ = (
        CheckConstraint(_CLASS, name="ck_severity_polygons_class"),
        Index("ix_severity_polygons_job_id", "job_id"),
        Index("ix_severity_polygons_geom", "geom", postgresql_using="gist"),
    )

    id: Mapped[int] = _counting_id()
    job_id: Mapped[uuid.UUID] = _job_id()
    severity_class: Mapped[int] = mapped_column("class")
    geom: Mapped[Any] = _geom("POLYGON")


class Building(Base):
    """A building footprint (spec §8.1). No address or owner is stored."""

    __tablename__ = "assets_buildings"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_assets_buildings_source"),
        CheckConstraint("source IN ('osm', 'msft')", name="ck_assets_buildings_source"),
        Index("ix_assets_buildings_geom", "geom", postgresql_using="gist"),
    )

    id: Mapped[int] = _counting_id()
    source: Mapped[str]
    source_id: Mapped[str]
    source_date: Mapped[date]
    geom: Mapped[Any] = _geom("MULTIPOLYGON")


class Road(Base):
    """An OpenStreetMap road (spec §8.1)."""

    __tablename__ = "assets_roads"
    __table_args__ = (
        UniqueConstraint("osm_id", name="uq_assets_roads_osm_id"),
        Index("ix_assets_roads_geom", "geom", postgresql_using="gist"),
    )

    id: Mapped[int] = _counting_id()
    osm_id: Mapped[int] = mapped_column(BigInteger)
    highway: Mapped[str]
    source_date: Mapped[date]
    geom: Mapped[Any] = _geom("LINESTRING")


class AffectedAsset(Base):
    """A building or road segment that a job found in a class (spec §8.2).

    The geometry is a copy and asset_id has no foreign key, so loading newer assets
    does not change old results.
    """

    __tablename__ = "affected_assets"
    __table_args__ = (
        CheckConstraint("asset_type IN ('building', 'road')", name="ck_affected_assets_type"),
        CheckConstraint("source IN ('osm', 'msft')", name="ck_affected_assets_source"),
        CheckConstraint(_CLASS, name="ck_affected_assets_class"),
        CheckConstraint(
            "(asset_type = 'road') = (length_km IS NOT NULL)", name="ck_affected_assets_length"
        ),
        Index("ix_affected_assets_geom", "geom", postgresql_using="gist"),
    )

    job_id: Mapped[uuid.UUID] = _job_id(primary_key=True)
    asset_type: Mapped[str] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    severity_class: Mapped[int] = mapped_column("class", primary_key=True, autoincrement=False)
    source: Mapped[str]
    length_km: Mapped[float | None]
    geom: Mapped[Any] = _geom("GEOMETRY")


class Recovery(Base):
    """Vegetation means of one class in one year (spec §8.4)."""

    __tablename__ = "recovery"
    __table_args__ = (
        CheckConstraint(_CLASS, name="ck_recovery_class"),
        CheckConstraint("valid_fraction BETWEEN 0 AND 1", name="ck_recovery_valid_fraction"),
    )

    job_id: Mapped[uuid.UUID] = _job_id(primary_key=True)
    year: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    severity_class: Mapped[int] = mapped_column("class", primary_key=True, autoincrement=False)
    ndvi_mean: Mapped[float | None]
    nbr_mean: Mapped[float | None]
    control_nbr_mean: Mapped[float | None]
    valid_fraction: Mapped[float]


class RecoveryMap(Base):
    """Map of a recovery job for one year (ADR 0033)."""

    __tablename__ = "recovery_maps"

    job_id: Mapped[uuid.UUID] = _job_id(primary_key=True)
    year: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    path: Mapped[str]
