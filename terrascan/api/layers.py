"""Map layers of a finished job (spec §12, §15.4).

A layer name picks a fixed file of the job, after the owner check. No path or address ever comes
from a user, because the library that reads the files opens any it is given.
"""

import logging
import uuid
from datetime import date
from typing import Annotated, Literal

from azure.core.exceptions import AzureError
from fastapi import APIRouter, Path, Request, Response
from geoalchemy2.shape import to_shape
from pydantic import BaseModel
from rasterio.errors import RasterioError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from terrascan.api.auth import CurrentUser, MapUser, SignedIn
from terrascan.api.db import Db, Sessions
from terrascan.api.errors import ApiError
from terrascan.api.jobs import owned_job, ready_job
from terrascan.api.tiles import draw
from terrascan.api.wording import CLASS_LABELS, DISCLAIMER
from terrascan.db.models import RecoveryMap, Result
from terrascan.pipeline.storage import Storage

logger = logging.getLogger(__name__)
router = APIRouter(tags=["layers"])

LayerName = Literal["best", "severity", "radar", "source", "before", "after", "forest"]
MIN_ZOOM, MAX_ZOOM = 5, 18

# Also different for people who do not see red and green apart (ADR 0027).
_SEVERITY_COLOURS = {1: "#5b9aa6", 2: "#f0c33c", 3: "#e9762b", 4: "#9c1c2e", 5: "#5b4bb7"}


class LegendEntry(BaseModel):
    value: int
    label: str
    colour: str


class Layer(BaseModel):
    name: LayerName
    title: str
    tiles: str  # URL template, needs the same Authorization header
    minzoom: int = MIN_ZOOM
    maxzoom: int = MAX_ZOOM
    legend: list[LegendEntry]  # empty for a photo


class LayersOut(BaseModel):
    layers: list[Layer]
    bounds: tuple[float, float, float, float]  # west, south, east, north
    s1_newest: date | None
    s2_newest: date | None
    disclaimer: str = DISCLAIMER


def _severity_legend(*classes: int) -> list[LegendEntry]:
    return [
        LegendEntry(value=c, label=CLASS_LABELS[c], colour=_SEVERITY_COLOURS[c]) for c in classes
    ]


_LAYERS: dict[LayerName, tuple[str, list[LegendEntry]]] = {
    "best": ("Best available", _severity_legend(1, 2, 3, 4, 5)),
    "forest": ("Forest only", _severity_legend(1, 2, 3, 4, 5)),
    "severity": ("Burn severity (optical)", _severity_legend(1, 2, 3, 4)),
    "radar": (
        "Burned area (radar)",
        [
            LegendEntry(value=1, label="Unburned", colour=_SEVERITY_COLOURS[1]),
            LegendEntry(value=2, label="Burned", colour=_SEVERITY_COLOURS[5]),
        ],
    ),
    "source": (
        "Sensor used",
        [
            LegendEntry(value=1, label="Optical (Sentinel-2)", colour="#4575b4"),
            LegendEntry(value=2, label="Radar (Sentinel-1)", colour="#f46d43"),
        ],
    ),
    "before": ("Photo before the fire", []),
    "after": ("Photo after the fire", []),
}


GREENNESS = [
    LegendEntry(value=1, label="Hardly any green", colour="#8a5a44"),
    LegendEntry(value=2, label="Some green", colour="#d9b45b"),
    LegendEntry(value=3, label="Mostly green", colour="#8fc05a"),
    LegendEntry(value=4, label="Like the forest nearby", colour="#1d7d4f"),
]


def _paths(sessions: Sessions, job_id: uuid.UUID, user: CurrentUser) -> dict[LayerName, str]:
    """The files of the job's layers. The owner check comes first."""
    with sessions() as db:
        job = ready_job(db, job_id, user)
        result = db.scalars(select(Result).where(Result.job_id == job.id)).one()
    found: dict[LayerName, str | None] = {
        "best": result.best_path,
        "forest": result.forest_path,
        "severity": result.severity_path,
        "radar": result.radar_path,
        "source": result.source_path,
        "before": result.before_path,
        "after": result.after_path,
    }
    return {name: path for name, path in found.items() if path}


@router.get("/jobs/{job_id}/layers")
def list_layers(job_id: uuid.UUID, sessions: Db, user: SignedIn, request: Request) -> LayersOut:
    paths = _paths(sessions, job_id, user)
    with sessions() as db:
        job = ready_job(db, job_id, user)
        bounds = to_shape(job.geom).bounds
    base = request.url.path.rstrip("/")
    return LayersOut(
        layers=[
            Layer(
                name=name,
                title=_LAYERS[name][0],
                tiles=f"{base}/{name}/tiles/{{z}}/{{x}}/{{y}}",
                legend=_LAYERS[name][1],
            )
            for name in paths
        ],
        bounds=bounds,
        s1_newest=job.s1_newest,
        s2_newest=job.s2_newest,
    )


@router.get(
    "/jobs/{job_id}/layers/{layer}/tiles/{z}/{x}/{y}",
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}, "description": "Map tile"},
        204: {"description": "Nothing here"},
    },
)
async def get_map_tile(
    job_id: uuid.UUID,
    layer: LayerName,
    z: Annotated[int, Path(ge=0, le=MAX_ZOOM)],
    x: Annotated[int, Path(ge=0)],
    y: Annotated[int, Path(ge=0)],
    sessions: Db,
    user: MapUser,
    request: Request,
) -> Response:
    paths = await run_in_threadpool(_paths, sessions, job_id, user)
    if layer not in paths:
        raise ApiError(404, "not_found", "This job does not have that layer.")
    return await _picture(request, paths[layer], _LAYERS[layer][1], z, x, y)


def _recovery_path(sessions: Sessions, job_id: uuid.UUID, year: int, user: CurrentUser) -> str:
    """The map of one year of a recovery job. The owner check comes first."""
    with sessions() as db:
        job = owned_job(db, job_id, user)
        path = db.scalar(
            select(RecoveryMap.path).where(RecoveryMap.job_id == job.id, RecoveryMap.year == year)
        )
    if path is None:
        raise ApiError(404, "not_found", "There is no recovery map of that year.")
    return path


@router.get(
    "/jobs/{job_id}/recovery/{year}/tiles/{z}/{x}/{y}",
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}, "description": "Map tile"},
        204: {"description": "Nothing here"},
    },
)
async def get_recovery_tile(
    job_id: uuid.UUID,
    year: Annotated[int, Path(ge=2017, le=2100)],
    z: Annotated[int, Path(ge=0, le=MAX_ZOOM)],
    x: Annotated[int, Path(ge=0)],
    y: Annotated[int, Path(ge=0)],
    sessions: Db,
    user: MapUser,
    request: Request,
) -> Response:
    """How green the burned ground is in one summer. job_id is the recovery job."""
    path = await run_in_threadpool(_recovery_path, sessions, job_id, year, user)
    return await _picture(request, path, GREENNESS, z, x, y)


async def _picture(
    request: Request, path: str, legend: list[LegendEntry], z: int, x: int, y: int
) -> Response:
    """One map tile of a file. path comes from our database."""
    if x >= 2**z or y >= 2**z:
        raise ApiError(404, "not_found", "There is no such map tile.")
    storage: Storage = request.app.state.storage
    colours = {entry.value: entry.colour for entry in legend} or None  # None for a photo

    def work() -> bytes | None:
        return draw(storage.finished(path), z, x, y, colours)

    try:
        async with request.app.state.drawing:
            png = await run_in_threadpool(work)
    except (RasterioError, OSError, AzureError) as error:
        # The type only: the message can have a path.
        logger.error("map tile failed: %s", type(error).__name__)
        raise ApiError(503, "no_map", "Map layers are not available right now.") from None
    if png is None:
        return Response(status_code=204)
    # A finished job does not change, so the browser may keep it.
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
