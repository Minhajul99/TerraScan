"""Which parts of a tile speak for a class: Grad-CAM on demand (spec §7.7, §12, ADR 0027)."""

import base64
import logging
import uuid
from datetime import date
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from terrascan.api.auth import CurrentUser, SignedIn
from terrascan.api.db import Db, Sessions
from terrascan.api.errors import ApiError
from terrascan.api.jobs import ready_job, tile_outline
from terrascan.api.wording import CLASS_LABELS, DISCLAIMER
from terrascan.db.cache import same_inputs
from terrascan.db.models import Composite, Job, JobTile, ModelVersion, TileResult
from terrascan.explain.contract import ExplainTask
from terrascan.grid.tiling import TileId
from terrascan.pipeline.windows import Window, previous_year

logger = logging.getLogger(__name__)
router = APIRouter(tags=["explain"])


class ExplainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tile_id: Annotated[str, Field(max_length=20)]
    class_id: Annotated[int, Field(ge=1, le=4)]


class ExplainOut(BaseModel):
    tile_id: str
    class_id: int
    label: str
    image: str  # a PNG as a data URL, more opaque where the model looked more
    outline: list[tuple[float, float]]  # corners in longitude and latitude, as in the job
    s2_newest: date | None
    sev_model_version: str
    pipeline_version: str
    disclaimer: str = DISCLAIMER


def _composite(db: Session, job: Job, tile: str, window: Window) -> str | None:
    return db.scalar(
        select(Composite.path).where(
            Composite.tile_id == tile,
            Composite.sensor == "s2",
            Composite.window_start == window.start,
            Composite.window_end == window.end,
            Composite.pipeline_version == job.pipeline_version,
        )
    )


def _task(
    sessions: Sessions, job_id: uuid.UUID, body: ExplainRequest, user: CurrentUser
) -> tuple[ExplainTask, dict[str, Any]]:
    """What the service needs, from our own records. The owner check comes first."""
    with sessions() as db:
        job = ready_job(db, job_id, user)
        mine = select(JobTile.status).where(
            JobTile.job_id == job.id, JobTile.tile_id == body.tile_id
        )
        if db.scalar(mine) != "done":
            raise ApiError(404, "not_found", "This job has no result for that square.")
        if job.sev_model_version is None or not (
            job.pre_start and job.pre_end and job.post_start and job.post_end
        ):
            raise ApiError(422, "no_optical", "Only the optical severity map can be explained.")
        used = db.scalar(
            select(TileResult.pre_fallback).where(
                TileResult.tile_id == body.tile_id, same_inputs(job)
            )
        )
        pre = Window(job.pre_start, job.pre_end)
        before = _composite(db, job, body.tile_id, previous_year(pre) if used else pre)
        after = _composite(db, job, body.tile_id, Window(job.post_start, job.post_end))
        weights = db.scalar(
            select(ModelVersion.weights_sha256).where(ModelVersion.id == job.sev_model_version)
        )
    if before is None or after is None:
        raise ApiError(
            409,
            "images_not_kept",
            "The images of this square were not kept, because new ones could still appear. "
            "Run the analysis again 5 days after the last day.",
        )
    if weights is None:
        logger.error("no weights are registered for %s", job.sev_model_version)
        raise ApiError(503, "no_explain", "Explanations are not available right now.")
    task = ExplainTask(
        before=before,
        after=after,
        class_id=body.class_id,
        model_version=job.sev_model_version,
        weights_sha256=weights,
    )
    about = {
        "s2_newest": job.s2_newest,
        "sev_model_version": job.sev_model_version,
        "pipeline_version": job.pipeline_version,
    }
    return task, about


@router.post("/jobs/{job_id}/explain")
async def explain_tile(
    job_id: uuid.UUID, body: ExplainRequest, sessions: Db, user: SignedIn, request: Request
) -> ExplainOut:
    task, about = await run_in_threadpool(_task, sessions, job_id, body, user)
    client: httpx.AsyncClient | None = request.app.state.explainer
    unavailable = ApiError(503, "no_explain", "Explanations are not available right now.")
    if client is None:
        raise unavailable
    # The service does one after the other. Without this, one user could keep it from all others.
    explaining: set[uuid.UUID] = request.app.state.explaining
    if user.id in explaining:
        raise ApiError(429, "one_at_a_time", "Wait for the explanation you asked for before.")
    explaining.add(user.id)
    try:
        answer = await client.post("/explain", json=task.model_dump())
    except httpx.HTTPError as error:
        logger.error("explain failed: %s", type(error).__name__)
        raise unavailable from None
    finally:
        explaining.discard(user.id)
    label = CLASS_LABELS[body.class_id]
    if answer.status_code == 204:
        raise ApiError(422, "class_not_there", f'The model did not find "{label}" in this square.')
    if answer.status_code != 200 or answer.headers.get("content-type") != "image/png":
        logger.error("explain failed: the service answered %d", answer.status_code)
        raise unavailable
    return ExplainOut(
        tile_id=body.tile_id,
        class_id=body.class_id,
        label=label,
        image="data:image/png;base64," + base64.b64encode(answer.content).decode(),
        outline=tile_outline(TileId.parse(body.tile_id)),
        **about,
    )
