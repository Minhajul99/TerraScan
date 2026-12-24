"""Known fires to pick from (spec §12)."""

import json
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from geoalchemy2 import functions as geo
from pydantic import BaseModel
from sqlalchemy import func, select

from terrascan.api.auth import SignedIn
from terrascan.api.db import Db
from terrascan.api.errors import ApiError
from terrascan.db.models import Fire

MAX_FIRES = 200
# About 50 m. Perimeters can have more points than a job may have, and a fire picked from
# this list becomes the area of a job.
SIMPLIFY_DEG = 0.0005

router = APIRouter(tags=["fires"])


class FireProperties(BaseModel):
    id: int
    source: str
    source_id: str
    name: str | None
    year: int
    start_date: date | None
    end_date: date | None
    dates_disagree: bool
    area_ha: float
    prescribed: bool


class FireFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: dict[str, Any]
    properties: FireProperties


class FireCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[FireFeature]
    truncated: bool  # there are more fires than this, zoom in or choose a year


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    """west,south,east,north in degrees."""
    error = ApiError(422, "bad_bbox", "bbox must be west,south,east,north in degrees.")
    try:
        west, south, east, north = map(float, text.split(","))
    except ValueError:
        raise error from None
    # Also false for NaN.
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise error
    return west, south, east, north


@router.get("/fires")
def list_fires(
    sessions: Db,
    _: SignedIn,
    bbox: Annotated[str | None, Query(max_length=100)] = None,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
) -> FireCollection:
    """The largest fires first. CNFDB fires without a perimeter are points."""
    query = (
        select(
            Fire,
            geo.ST_AsGeoJSON(func.ST_SimplifyPreserveTopology(Fire.geom, SIMPLIFY_DEG), 5).label(
                "shape"
            ),
        )
        .order_by(Fire.area_ha.desc(), Fire.id)
        .limit(MAX_FIRES + 1)
    )
    if bbox is not None:
        query = query.where(
            geo.ST_Intersects(Fire.geom, func.ST_MakeEnvelope(*parse_bbox(bbox), 4326))
        )
    if year is not None:
        query = query.where(Fire.year == year)
    with sessions() as db:
        rows = db.execute(query).all()
    return FireCollection(
        features=[
            FireFeature(
                geometry=json.loads(row.shape),
                properties=FireProperties.model_validate(row.Fire, from_attributes=True),
            )
            for row in rows[:MAX_FIRES]
        ],
        truncated=len(rows) > MAX_FIRES,
    )
