"""Known fires to pick from (spec §12)."""

import json
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from geoalchemy2 import functions as geo
from pydantic import BaseModel
from sqlalchemy import case, func, select

from terrascan.api.area import MAX_AREA_KM2, MAX_VERTICES
from terrascan.api.auth import SignedIn
from terrascan.api.db import Db
from terrascan.api.errors import ApiError
from terrascan.db.models import Fire

MAX_FIRES = 200
# The outlines in the list are only for looking at. Their detail follows the width of the view:
# full outlines of 200 fires are over 20 MB and can take minutes (ADR 0026).
VIEW_STEPS = 1000
WIDEST_VIEW = 90.0  # degrees, about Canada. Also used without a bbox.
# The outline of one fire becomes the area of a job, so it stays valid and under MAX_VERTICES.
# About 50 m first, then twice as coarse each time.
OUTLINE_DEG = [0.0005 * 2**n for n in range(8)]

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
    has_outline: bool  # False: only a point is known, the user has to draw the area


class FireFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: dict[str, Any]
    properties: FireProperties


class FireCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[FireFeature]
    truncated: bool  # there are more fires than this, zoom in or choose a year


_HAS_OUTLINE = (func.ST_Dimension(Fire.geom) == 2).label("has_outline")


def _feature(fire: Fire, shape: str, has_outline: bool) -> FireFeature:
    columns = {
        name: getattr(fire, name) for name in FireProperties.model_fields.keys() - {"has_outline"}
    }
    return FireFeature(
        geometry=json.loads(shape),
        properties=FireProperties(**columns, has_outline=has_outline),
    )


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
    """The largest fires first, with outlines to look at. /fires/{id} has the one to use."""
    view = parse_bbox(bbox) if bbox is not None else None
    width = min(view[2] - view[0], WIDEST_VIEW) if view else WIDEST_VIEW
    # Null or empty when the fire is smaller than a step. Then a point has to do.
    outline = func.ST_Simplify(Fire.geom, width / VIEW_STEPS)
    shape = case(
        (func.coalesce(func.ST_IsEmpty(outline), True), func.ST_PointOnSurface(Fire.geom)),
        else_=outline,
    )
    query = (
        select(Fire, geo.ST_AsGeoJSON(shape, 5).label("shape"), _HAS_OUTLINE)
        .order_by(Fire.area_ha.desc(), Fire.id)
        .limit(MAX_FIRES + 1)
    )
    if view is not None:
        query = query.where(geo.ST_Intersects(Fire.geom, func.ST_MakeEnvelope(*view, 4326)))
    if year is not None:
        query = query.where(Fire.year == year)
    with sessions() as db:
        rows = db.execute(query).all()
    return FireCollection(
        features=[_feature(row.Fire, row.shape, row.has_outline) for row in rows[:MAX_FIRES]],
        truncated=len(rows) > MAX_FIRES,
    )


@router.get("/fires/{fire_id}")
def get_fire(fire_id: int, sessions: Db, _: SignedIn) -> FireFeature:
    """One fire, with an outline that can be the area of a job."""
    with sessions() as db:
        row = (
            db.execute(select(Fire, _HAS_OUTLINE).where(Fire.id == fire_id)).one_or_none()
            if fire_id < 2**63
            else None
        )
        if row is None:
            raise ApiError(404, "not_found", "There is no such fire.")
        fire = row.Fire
        if not row.has_outline:
            raise ApiError(422, "no_outline", "No outline of this fire is known. Draw the area.")
        if fire.area_ha > MAX_AREA_KM2 * 100:
            raise ApiError(
                422,
                "too_large",
                f"This fire is larger than {MAX_AREA_KM2:g} km². Draw the part that you need.",
                {"area_km2": round(fire.area_ha / 100, 1), "max_km2": MAX_AREA_KM2},
            )
        for step in OUTLINE_DEG:
            outline = func.ST_SimplifyPreserveTopology(Fire.geom, step)
            shape, points = db.execute(
                select(geo.ST_AsGeoJSON(outline, 5), func.ST_NPoints(outline)).where(
                    Fire.id == fire_id
                )
            ).one()
            if points <= MAX_VERTICES:
                return _feature(fire, shape, True)
    raise ApiError(422, "too_many_vertices", "This outline is too detailed. Draw the area.")
