"""Start a severity job and follow it (spec §10, §12)."""

import logging
import uuid
from datetime import date, datetime, timedelta
from functools import lru_cache
from itertools import groupby
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter, Request, Response
from geoalchemy2.shape import from_shape, to_shape
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pyproj import Transformer
from shapely.geometry import MultiPolygon, box, mapping
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from terrascan.api.area import AreaGeometry, check_area
from terrascan.api.auth import CurrentUser, SignedIn
from terrascan.api.db import Db
from terrascan.api.errors import ApiError
from terrascan.api.settings import ApiSettings
from terrascan.api.windows import DateWindow, check_windows, seasons_differ, today_utc
from terrascan.api.wording import CLASS_LABELS, DISCLAIMER, LAND_LABELS
from terrascan.db.cache import has_land, has_photos, same_inputs, settled
from terrascan.db.models import (
    Area,
    Job,
    JobTile,
    LandStat,
    ModelVersion,
    RemovedJob,
    SeverityStat,
    TileResult,
)
from terrascan.grid.tiling import TileId, tile_bounds, tiles_covering
from terrascan.logs import job_context
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.telemetry import current_trace, tracer

logger = logging.getLogger(__name__)
router = APIRouter(tags=["jobs"])

FINISHED = ("succeeded", "partial", "failed", "cancelled")
MODEL_OF_SENSOR = {"s2": "sev", "s1": "sar"}
# Any fixed number. Job creation holds this lock, so the limits are counted one at a time.
_CREATE_LOCK = 5_600_001

Sensor = Literal["s1", "s2"]


class NewJob(BaseModel):
    """A severity job for a drawn area or a saved one."""

    model_config = ConfigDict(extra="forbid")

    geometry: AreaGeometry | None = None
    area_id: uuid.UUID | None = None
    fire_start: date
    pre: DateWindow
    post: DateWindow
    sensors: Annotated[set[Sensor], Field(min_length=1)] = {"s1", "s2"}

    @model_validator(mode="after")
    def _one_area(self) -> "NewJob":
        if (self.geometry is None) == (self.area_id is None):
            raise ValueError("give either geometry or area_id")
        return self


class TileStatus(BaseModel):
    tile_id: str
    year: int | None  # recovery jobs have one task per tile and year
    status: Literal["waiting", "running", "done", "failed"]
    outline: list[tuple[float, float]]  # corners in longitude and latitude


class JobOut(BaseModel):
    id: uuid.UUID
    job_type: str
    parent_job_id: uuid.UUID | None  # the severity job that a recovery job follows
    status: str
    geometry: dict[str, Any]
    fire_start: date
    pre: DateWindow | None
    post: DateWindow | None
    sensors: list[Sensor]
    season_mismatch: bool
    created_at: datetime
    finished_at: datetime | None
    seconds: float | None  # from start to finish
    tiles_total: int
    tiles_done: int
    tiles_failed: int  # the map has a gap here
    tiles: list[TileStatus]
    s1_newest: date | None
    s2_newest: date | None
    sev_model_version: str | None
    sar_model_version: str | None
    pipeline_version: str
    message: str | None  # why the job failed
    disclaimer: str = DISCLAIMER


_TILE_STATUS: dict[str, Literal["waiting", "running", "done", "failed"]] = {
    "pending": "waiting",
    "retry": "waiting",
    "claimed": "running",
    "done": "done",
    "dead": "failed",
    "cancelled": "waiting",  # nobody will work on it. The status of the job says why.
}


@lru_cache(maxsize=4096)
def tile_outline(tile: TileId) -> list[tuple[float, float]]:
    """Corners of a tile in longitude and latitude, anticlockwise and closed."""
    corners = np.array(box(*tile_bounds(tile)).exterior.coords)
    to_lonlat = Transformer.from_crs(tile.epsg, 4326, always_xy=True)
    lon, lat = to_lonlat.transform(corners[:, 0], corners[:, 1])
    return [(round(float(x), 6), round(float(y), 6)) for x, y in zip(lon, lat, strict=True)]


def owned_job(db: Session, job_id: uuid.UUID, user: CurrentUser) -> Job:
    """The job, only if it belongs to the user. Otherwise 404, as if it did not exist."""
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if job is None:
        raise ApiError(404, "not_found", "There is no such job.")
    return job


def describe(db: Session, job: Job) -> JobOut:
    tiles = db.execute(
        select(JobTile.tile_id, JobTile.year, JobTile.status)
        .where(JobTile.job_id == job.id)
        .order_by(JobTile.id)
    ).all()
    statuses = [_TILE_STATUS[t.status] for t in tiles]

    def window(start: date | None, end: date | None) -> DateWindow | None:
        return DateWindow(start=start, end=end) if start and end else None

    return JobOut(
        id=job.id,
        job_type=job.job_type,
        parent_job_id=job.parent_job_id,
        status=job.status,
        geometry=mapping(to_shape(job.geom)),
        fire_start=job.fire_start,
        pre=window(job.pre_start, job.pre_end),
        post=window(job.post_start, job.post_end),
        sensors=job.sensors,  # type: ignore[arg-type]  # checked by the database
        season_mismatch=job.season_mismatch,
        created_at=job.created_at,
        finished_at=job.finished_at,
        seconds=(job.finished_at - job.created_at).total_seconds() if job.finished_at else None,
        tiles_total=len(tiles),
        tiles_done=statuses.count("done"),
        tiles_failed=statuses.count("failed"),
        tiles=[
            TileStatus(
                tile_id=t.tile_id,
                year=t.year,
                status=status,
                outline=tile_outline(TileId.parse(t.tile_id)),
            )
            for t, status in zip(tiles, statuses, strict=True)
        ],
        s1_newest=job.s1_newest,
        s2_newest=job.s2_newest,
        sev_model_version=job.sev_model_version,
        sar_model_version=job.sar_model_version,
        pipeline_version=job.pipeline_version,
        # job.error is for us. It can name files and services.
        message="The analysis did not succeed. Try again later."
        if job.status == "failed"
        else None,
    )


def lock_job_creation(db: Session) -> None:
    db.execute(select(func.pg_advisory_xact_lock(_CREATE_LOCK)))


def check_limits(db: Session, user: CurrentUser, settings: ApiSettings) -> None:
    """Jobs per day and running jobs (spec §12). Call it with the lock held."""
    recent = Job.created_at > func.now() - timedelta(days=1)

    def count(*where: Any) -> int:
        return db.scalar(select(func.count()).select_from(Job).where(*where)) or 0

    if count(Job.user_id == user.id, Job.status.not_in(FINISHED)) >= settings.user_running_jobs:
        raise ApiError(
            429,
            "too_many_running",
            "Wait until one of your running jobs is finished.",
            {"limit": settings.user_running_jobs},
        )
    if count(Job.user_id == user.id, recent) >= settings.user_jobs_per_day:
        raise ApiError(
            429,
            "daily_limit",
            "You have reached the number of jobs per day.",
            {"limit": settings.user_jobs_per_day},
        )
    deleted = RemovedJob.created_at > func.now() - timedelta(days=1)
    gone = db.scalar(select(func.count()).select_from(RemovedJob).where(deleted)) or 0
    if count(recent) + gone >= settings.jobs_per_day:
        raise ApiError(429, "daily_limit", "TerraScan has reached its number of jobs for today.")


def _stop(db: Session, job_id: uuid.UUID, user: CurrentUser) -> None:
    """Cancel an owned job. First the tasks and then the job, the same order as in the worker."""
    db.execute(
        update(JobTile)
        .where(JobTile.job_id == job_id, JobTile.status.in_(("pending", "retry", "claimed")))
        .values(status="cancelled", lease_until=None)
    )
    db.execute(
        update(Job)
        .where(Job.id == job_id, Job.user_id == user.id, Job.status.not_in(FINISHED))
        .values(status="cancelled", finished_at=func.now(), merge_lease_until=None)
    )


def wake_worker(request: Request, sessions: Db, job_id: uuid.UUID, user: CurrentUser) -> None:
    """In Azure the worker sleeps (ADR 0041). Call it after the new job is stored.

    Without a worker the job would wait forever, so it is stopped and the user can try again.
    """
    wake = request.app.state.wake
    if wake is None or wake.ring():
        return
    with sessions() as db, db.begin():
        _stop(db, job_id, user)
    with job_context(job_id):
        logger.error("job stopped, because no worker could be woken")
    raise ApiError(503, "not_started", "The analysis could not start. Try again in a few minutes.")


def _active_models(db: Session, sensors: list[Sensor]) -> dict[str, str]:
    kinds = [MODEL_OF_SENSOR[s] for s in sensors]
    rows = db.execute(
        select(ModelVersion.kind, ModelVersion.id).where(
            ModelVersion.active, ModelVersion.kind.in_(kinds)
        )
    )
    found = {row.kind: row.id for row in rows}
    if set(found) != set(kinds):
        logger.error("no active model for %s", sorted(set(kinds) - set(found)))
        raise ApiError(503, "no_model", "The analysis is not available right now.")
    return found


def _area_of(
    sessions: Db, body: NewJob, user: CurrentUser
) -> tuple[MultiPolygon, int, list[TileId]]:
    """Polygon, UTM zone and tiles of the drawn or saved area."""
    if body.geometry is not None:
        drawn = check_area(body.geometry)
        return drawn.geom, drawn.epsg, drawn.tiles
    with sessions() as db:
        saved = db.scalar(select(Area.geom).where(Area.id == body.area_id, Area.user_id == user.id))
    if saved is None:
        raise ApiError(404, "not_found", "There is no such area.")
    geom = to_shape(saved)
    assert isinstance(geom, MultiPolygon)  # noqa: S101 - the column type
    cover = tiles_covering(geom)  # checked when it was saved
    return geom, cover.epsg, cover.tiles


@router.post(
    "/jobs", status_code=202, responses={200: {"model": JobOut, "description": "All from cache"}}
)
def start_job(
    body: NewJob, sessions: Db, user: SignedIn, request: Request, response: Response
) -> JobOut:
    """Queue one task per tile. 200 instead of 202 when every tile was already in the cache."""
    pre, post = body.pre.to_window(), body.post.to_window()
    check_windows(body.fire_start, pre, post, today_utc())
    geom, epsg, tiles = _area_of(sessions, body, user)
    sensors: list[Sensor] = sorted(body.sensors)
    with (
        tracer.start_as_current_span("job.create") as span,
        sessions() as db,
        db.begin(),
    ):
        lock_job_creation(db)
        check_limits(db, user, request.app.state.settings)
        models = _active_models(db, sensors)
        job = Job(
            user_id=user.id,
            area_id=body.area_id,
            job_type="severity",
            geom=from_shape(geom, srid=4326),
            epsg=epsg,
            fire_start=body.fire_start,
            pre_start=pre.start,
            pre_end=pre.end,
            post_start=post.start,
            post_end=post.end,
            sensors=list(sensors),
            season_mismatch=seasons_differ(pre, post),
            sev_model_version=models.get("sev"),
            sar_model_version=models.get("sar"),
            pipeline_version=PIPELINE_VERSION,
            traceparent=current_trace(),
        )
        db.add(job)
        db.flush()
        names = [str(tile) for tile in tiles]
        cached = set(
            db.scalars(
                select(TileResult.tile_id).where(
                    TileResult.tile_id.in_(names),
                    same_inputs(job),
                    settled(),
                    has_photos(),
                    has_land(),
                )
            )
        )
        db.add_all(
            JobTile(job_id=job.id, tile_id=name, status="done" if name in cached else "pending")
            for name in names
        )
        db.flush()
        db.refresh(job)
        span.set_attributes({"job.id": str(job.id), "tiles": len(names), "cached": len(cached)})
        with job_context(job.id):
            logger.info("job created: %d tiles, %d from cache", len(names), len(cached))
        if len(cached) == len(names):
            response.status_code = 200
        created = describe(db, job)
    wake_worker(request, sessions, created.id, user)
    return created


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, sessions: Db, user: SignedIn) -> JobOut:
    with sessions() as db:
        return describe(db, owned_job(db, job_id, user))


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: uuid.UUID, sessions: Db, user: SignedIn) -> JobOut:
    """Stop a job. What is finished stays in the cache, so the same job later starts from there.

    Workers notice it within seconds. A job that has already ended does not change.
    """
    with sessions() as db, db.begin():
        job = owned_job(db, job_id, user)
        _stop(db, job.id, user)
        db.refresh(job)
        with job_context(job.id):
            logger.info("job stopped by the user, or already over: %s", job.status)
        return describe(db, job)


UNBURNED = 1
LAND_YEAR = 2021  # of the WorldCover map


class ClassArea(BaseModel):
    severity_class: int
    label: str
    area_km2: float
    uncertain_km2: float  # the model was less than 50% sure, not part of area_km2


class LandArea(BaseModel):
    land: int  # WorldCover class
    label: str
    classes: list[ClassArea]


class SeverityOut(BaseModel):
    classes: list[ClassArea]
    land: list[LandArea]  # most burned first, empty for a result from before ADR 0031
    land_is_later: bool  # the land map is not older than the fire, so burned forest can be missing
    s1_newest: date | None
    s2_newest: date | None
    sev_model_version: str | None
    sar_model_version: str | None
    pipeline_version: str
    disclaimer: str = DISCLAIMER


def ready_job(db: Session, job_id: uuid.UUID, user: CurrentUser) -> Job:
    """An owned severity job that has a map."""
    job = owned_job(db, job_id, user)
    if job.job_type != "severity":
        raise ApiError(404, "not_found", "A recovery job has no map of its own.")
    if job.status not in ("succeeded", "partial"):
        raise ApiError(409, "not_finished", "This job has no result yet.", {"status": job.status})
    return job


def _area(row: SeverityStat | LandStat) -> ClassArea:
    return ClassArea(
        severity_class=row.severity_class,
        label=CLASS_LABELS[row.severity_class],
        area_km2=row.area_km2,
        uncertain_km2=row.uncertain_km2,
    )


def _burned(areas: list[ClassArea]) -> float:
    return sum(a.area_km2 for a in areas if a.severity_class != UNBURNED)


@router.get("/jobs/{job_id}/severity")
def get_severity(job_id: uuid.UUID, sessions: Db, user: SignedIn) -> SeverityOut:
    """Area per class of the best-available layer, also for each kind of land."""
    with sessions() as db:
        job = ready_job(db, job_id, user)
        stats = db.scalars(
            select(SeverityStat)
            .where(SeverityStat.job_id == job.id)
            .order_by(SeverityStat.severity_class)
        ).all()
        land = db.scalars(
            select(LandStat)
            .where(LandStat.job_id == job.id)
            .order_by(LandStat.land, LandStat.severity_class)
        ).all()
    kinds = {kind: [_area(s) for s in rows] for kind, rows in groupby(land, lambda s: s.land)}
    return SeverityOut(
        classes=[_area(s) for s in stats],
        land=[
            LandArea(land=kind, label=LAND_LABELS[kind], classes=areas)
            for kind, areas in sorted(kinds.items(), key=lambda item: -_burned(item[1]))
        ],
        land_is_later=job.fire_start is not None and job.fire_start.year <= LAND_YEAR,
        s1_newest=job.s1_newest,
        s2_newest=job.s2_newest,
        sev_model_version=job.sev_model_version,
        sar_model_version=job.sar_model_version,
        pipeline_version=job.pipeline_version,
    )
