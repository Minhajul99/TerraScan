"""Check a user's polygon (spec §10.1)."""

from dataclasses import dataclass
from typing import Annotated, Literal

import shapely
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, RootModel
from pyproj import Geod
from shapely.geometry import MultiPolygon, Polygon

from terrascan.api.errors import ApiError
from terrascan.grid.region import canada_region
from terrascan.grid.tiling import MAX_TILES_PER_JOB, TileId, TooManyTilesError, tiles_covering

MAX_AREA_KM2 = 500.0
MAX_VERTICES = 5000

_GEOD = Geod(ellps="WGS84")

Position = Annotated[list[FiniteFloat], Field(min_length=2, max_length=3)]
Rings = list[list[Position]]


class PolygonGeometry(BaseModel):
    """GeoJSON Polygon in longitude and latitude."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["Polygon"]
    coordinates: Rings


class MultiPolygonGeometry(BaseModel):
    """GeoJSON MultiPolygon in longitude and latitude."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["MultiPolygon"]
    coordinates: list[Rings]


class AreaGeometry(
    RootModel[Annotated[PolygonGeometry | MultiPolygonGeometry, Field(discriminator="type")]]
):
    """One of the two shapes an area can have."""


@dataclass(frozen=True)
class CheckedArea:
    geom: MultiPolygon  # longitude and latitude
    area_km2: float
    epsg: int
    tiles: list[TileId]


def _invalid(reason: str) -> ApiError:
    return ApiError(422, "invalid_geometry", f"The area is not a valid polygon: {reason}.")


def _polygons(geometry: AreaGeometry) -> list[Rings]:
    shape = geometry.root
    return [shape.coordinates] if isinstance(shape, PolygonGeometry) else shape.coordinates


def check_area(geometry: AreaGeometry) -> CheckedArea:
    """The area as a MultiPolygon with its tiles, or an ApiError with a code of spec §10.1."""
    polygons = _polygons(geometry)
    vertices = sum(len(ring) for rings in polygons for ring in rings)
    if vertices > MAX_VERTICES:  # first, so a huge shape costs nothing
        raise ApiError(
            422,
            "too_many_vertices",
            f"The area has more than {MAX_VERTICES} points. Draw a simpler shape.",
            {"vertices": vertices, "max_vertices": MAX_VERTICES},
        )
    points = [point for rings in polygons for ring in rings for point in ring]
    if not all(-180 <= p[0] <= 180 and -90 <= p[1] <= 90 for p in points):
        raise _invalid("a point is outside the longitude and latitude range")
    if not polygons or not all(polygons):
        raise _invalid("it has no outline")
    try:
        geom = MultiPolygon(
            [
                Polygon([p[:2] for p in rings[0]], [[p[:2] for p in hole] for hole in rings[1:]])
                for rings in polygons
            ]
        )
    except ValueError:
        raise _invalid("an outline has too few points") from None
    if not geom.is_valid:
        raise _invalid(shapely.is_valid_reason(geom))
    area_km2 = abs(_GEOD.geometry_area_perimeter(shapely.orient_polygons(geom))[0]) / 1e6
    if geom.is_empty or area_km2 == 0:
        raise _invalid("it has no area")
    if area_km2 > MAX_AREA_KM2:
        raise ApiError(
            422,
            "too_large",
            f"The area is larger than {MAX_AREA_KM2:g} km².",
            {"area_km2": round(area_km2, 1), "max_km2": MAX_AREA_KM2},
        )
    if not canada_region().covers(geom):
        raise ApiError(422, "outside_region", "The area must be inside Canada.")
    try:
        cover = tiles_covering(geom)
    except TooManyTilesError:
        raise ApiError(
            422,
            "too_large",
            f"The area is too spread out: it needs more than {MAX_TILES_PER_JOB} map tiles.",
            {"area_km2": round(area_km2, 1), "max_tiles": MAX_TILES_PER_JOB},
        ) from None
    return CheckedArea(geom, area_km2, cover.epsg, cover.tiles)
