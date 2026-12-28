"""Vegetation in the years after a fire (spec §8.4)."""

import logging
import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Request, Response
from geoalchemy2.shape import to_shape
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from terrascan.api.auth import SignedIn
from terrascan.api.db import Db
from terrascan.api.errors import ApiError
from terrascan.api.jobs import (
    FINISHED,
    JobOut,
    check_limits,
    describe,
    lock_job_creation,
    ready_job,
    wake_worker,
)
from terrascan.api.layers import GREENNESS, LegendEntry
from terrascan.api.windows import today_utc
from terrascan.api.wording import CLASS_LABELS, DISCLAIMER
from terrascan.db.models import Job, JobTile, Recovery, RecoveryMap
from terrascan.grid.tiling import tiles_near
from terrascan.logs import job_context
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import summer
from terrascan.recovery.series import recovery_index
from terrascan.telemetry import current_trace, tracer

logger = logging.getLogger(__name__)
router = APIRouter(tags=["recovery"])

RING_REACH_M = 2000.0  # the control ring can lie this far outside the area
MAX_YEARS = 10


class NewRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    years: Annotated[set[int], Field(min_length=1, max_length=MAX_YEARS)] | None = None


class RecoveryYear(BaseModel):
    year: int
    severity_class: int
    label: str
    ndvi_mean: float | None
    nbr_mean: float | None
    control_nbr_mean: float | None  # unburned forest 0.5 to 2 km away, in the same summer
    recovery_index: float | None  # nbr_mean / control_nbr_mean. 1 is the level of that forest.
    valid_fraction: float  # share of the pixels with a clear view


class YearMap(BaseModel):
    year: int
    tiles: str  # URL template, needs the same Authorization header


class RecoveryOut(BaseModel):
    job_id: uuid.UUID  # the recovery job, to follow it
    status: str
    years: list[int]
    series: list[RecoveryYear]  # empty until the job is finished
    maps: list[YearMap]  # years with enough unburned forest nearby to compare with
    legend: list[LegendEntry]  # of the maps
    s2_newest: date | None
    sev_model_version: str | None
    sar_model_version: str | None
    pipeline_version: str
    disclaimer: str = DISCLAIMER


def usable_years(fire_start: date, today: date) -> list[int]:
    """The summers after the fire that are over, the last MAX_YEARS of them."""
    last = today.year if summer(today.year).end < today else today.year - 1
    return list(range(fire_start.year + 1, last + 1))[-MAX_YEARS:]


def _years(asked: set[int] | None, fire_start: date) -> list[int]:
    possible = usable_years(fire_start, today_utc())
    if not possible:
        raise ApiError(
            422, "no_summer_yet", "There has been no full summer (to 15 September) since the fire."
        )
    if asked is None:
        return possible
    if not asked <= set(possible):
        raise ApiError(
            422,
            "bad_years",
            "Choose years from the first summer after the fire to the last full one.",
            {"possible": possible},
        )
    return sorted(asked)


def _years_of(db: Session, job: Job) -> list[int]:
    query = select(JobTile.year).where(JobTile.job_id == job.id).distinct().order_by(JobTile.year)
    return [year for year in db.scalars(query) if year is not None]


def _finished_before(db: Session, parent: Job, years: list[int]) -> dict[tuple[str, int], Any]:
    """Sums of the tiles that an earlier recovery job of this map finished, such as a stopped one.

    Those from before ADR 0033 have no picture, and are done again.
    """
    query = (
        select(JobTile.tile_id, JobTile.year, JobTile.stats)
        .join(Job, Job.id == JobTile.job_id)
        .where(
            Job.parent_job_id == parent.id,
            Job.user_id == parent.user_id,
            Job.pipeline_version == PIPELINE_VERSION,
            JobTile.status == "done",
            JobTile.year.in_(years),
            JobTile.stats.has_key("nbr"),
        )
    )
    return {(tile, year): stats for tile, year, stats in db.execute(query) if year is not None}


def _still_good(db: Session, job: Job) -> bool:
    """The job runs, or it has its maps."""
    if job.status not in FINISHED:
        return True
    with_map = select(func.count()).select_from(JobTile).where(JobTile.job_id == job.id)
    return not db.scalar(with_map.where(~JobTile.stats.has_key("nbr")))


@router.post(
    "/jobs/{job_id}/recovery",
    status_code=202,
    responses={200: {"model": JobOut, "description": "The same analysis exists already"}},
)
def start_recovery(
    job_id: uuid.UUID,
    sessions: Db,
    user: SignedIn,
    request: Request,
    response: Response,
    body: NewRecovery | None = None,
) -> JobOut:
    """Queue one task per tile and year. Without years: every full summer since the fire."""
    with (
        tracer.start_as_current_span("recovery.create"),
        sessions() as db,
        db.begin(),
    ):
        parent = ready_job(db, job_id, user)
        years = _years(body.years if body else None, parent.fire_start)
        lock_job_creation(db)
        same = db.scalars(
            select(Job).where(
                Job.parent_job_id == parent.id,
                Job.user_id == user.id,
                Job.pipeline_version == PIPELINE_VERSION,
                Job.status.not_in(("failed", "partial", "cancelled")),
            )
        )
        for job in same:
            if _years_of(db, job) == years and _still_good(db, job):
                response.status_code = 200
                return describe(db, job)
        check_limits(db, user, request.app.state.settings)
        tiles = tiles_near(to_shape(parent.geom), parent.epsg, RING_REACH_M)
        job = Job(
            user_id=user.id,
            job_type="recovery",
            parent_job_id=parent.id,
            geom=parent.geom,
            epsg=parent.epsg,
            fire_start=parent.fire_start,
            sensors=["s2"],
            sev_model_version=parent.sev_model_version,
            sar_model_version=parent.sar_model_version,
            pipeline_version=PIPELINE_VERSION,
            traceparent=current_trace(),
        )
        db.add(job)
        db.flush()
        known = _finished_before(db, parent, years)
        for year in years:
            for tile in tiles:
                stats = known.get((str(tile), year))
                db.add(
                    JobTile(
                        job_id=job.id,
                        tile_id=str(tile),
                        year=year,
                        status="done" if stats else "pending",
                        stats=stats,
                    )
                )
        db.flush()
        db.refresh(job)
        with job_context(job.id):
            logger.info(
                "recovery job created: %d tiles, %d years, %d of them known",
                len(tiles),
                len(years),
                len(known),
            )
        created = describe(db, job)
    wake_worker(request, sessions, created.id, user)
    return created


@router.get("/jobs/{job_id}/recovery")
def get_recovery(job_id: uuid.UUID, sessions: Db, user: SignedIn, request: Request) -> RecoveryOut:
    """The latest recovery job of a severity job."""
    with sessions() as db:
        parent = ready_job(db, job_id, user)
        job = db.scalar(
            select(Job)
            .where(Job.parent_job_id == parent.id, Job.user_id == user.id)
            .order_by(Job.created_at.desc(), Job.id)
            .limit(1)
        )
        if job is None:
            raise ApiError(404, "not_found", "There is no recovery analysis of this job yet.")
        rows = db.scalars(
            select(Recovery)
            .where(Recovery.job_id == job.id)
            .order_by(Recovery.year, Recovery.severity_class)
        ).all()
        maps = db.scalars(
            select(RecoveryMap.year).where(RecoveryMap.job_id == job.id).order_by(RecoveryMap.year)
        ).all()
        root = request.url.path.removesuffix(f"/{job_id}/recovery")
        return RecoveryOut(
            job_id=job.id,
            status=job.status,
            years=_years_of(db, job),
            series=[
                RecoveryYear(
                    year=row.year,
                    severity_class=row.severity_class,
                    label=CLASS_LABELS[row.severity_class],
                    ndvi_mean=row.ndvi_mean,
                    nbr_mean=row.nbr_mean,
                    control_nbr_mean=row.control_nbr_mean,
                    recovery_index=recovery_index(row.nbr_mean, row.control_nbr_mean),
                    valid_fraction=row.valid_fraction,
                )
                for row in rows
            ],
            maps=[
                YearMap(year=year, tiles=f"{root}/{job.id}/recovery/{year}/tiles/{{z}}/{{x}}/{{y}}")
                for year in maps
            ],
            legend=GREENNESS,
            s2_newest=job.s2_newest,
            sev_model_version=job.sev_model_version,
            sar_model_version=job.sar_model_version,
            pipeline_version=job.pipeline_version,
        )
