"""Fixed tile grid (spec §4, ADR 0010). FROZEN: changing it invalidates every cache.

- CRS: UTM, WGS84, northern hemisphere (EPSG:326xx), zone of the polygon centroid.
- Pixels: 10 m. Tiles: 256 x 256 px = 2560 m, aligned to multiples of 2560 m.
- Tile ID: "{epsg}-{col:04d}-{row:04d}", col = floor(x / 2560), row = floor(y / 2560).
"""

import math
import re
from dataclasses import dataclass

import numpy as np
import shapely
from numpy.typing import NDArray
from pyproj import Transformer
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

PIXEL_SIZE_M = 10
TILE_SIZE_PX = 256
TILE_SIZE_M = PIXEL_SIZE_M * TILE_SIZE_PX  # 2560
MAX_TILES_PER_JOB = 120

_TILE_ID_RE = re.compile(r"^(326(?:0[1-9]|[1-5]\d|60))-(\d{4})-(\d{4})$")

Bounds = tuple[float, float, float, float]


class TooManyTilesError(ValueError):
    """The polygon needs more tiles than one job may have."""


def utm_epsg(lon: float, lat: float) -> int:
    """EPSG code of the northern-hemisphere UTM zone that contains (lon, lat)."""
    if not (-180.0 <= lon < 180.0) or not (0.0 <= lat <= 84.0):
        raise ValueError(f"({lon}, {lat}) is outside northern-hemisphere UTM")
    zone = math.floor((lon + 180.0) / 6.0) + 1
    return 32600 + zone


@dataclass(frozen=True, order=True)
class TileId:
    """One grid tile. Sorts by (epsg, col, row)."""

    epsg: int
    col: int
    row: int

    def __str__(self) -> str:
        return f"{self.epsg}-{self.col:04d}-{self.row:04d}"

    @classmethod
    def parse(cls, text: str) -> "TileId":
        match = _TILE_ID_RE.match(text)
        if match is None:
            raise ValueError(f"not a tile ID: {text!r}")
        epsg, col, row = match.groups()
        return cls(int(epsg), int(col), int(row))


def tile_at(epsg: int, x: float, y: float) -> TileId:
    """Tile containing the UTM point (x, y). Lower and left edges belong to the tile."""
    return TileId(epsg, math.floor(x / TILE_SIZE_M), math.floor(y / TILE_SIZE_M))


GROUP_TILES = 4  # tiles along one side of a group, about one block of a Sentinel-2 file


def group_of(tile: TileId) -> list[TileId]:
    """The tile and its neighbours that are processed together (ADR 0032).

    Only a way to share downloads. It changes neither the grid nor a result.
    """
    left, low = (n // GROUP_TILES * GROUP_TILES for n in (tile.col, tile.row))
    return [
        TileId(tile.epsg, col, row)
        for row in range(low, low + GROUP_TILES)
        for col in range(left, left + GROUP_TILES)
    ]


def tile_bounds(tile: TileId) -> Bounds:
    """(minx, miny, maxx, maxy) of the tile in metres, in its UTM zone."""
    minx = tile.col * TILE_SIZE_M
    miny = tile.row * TILE_SIZE_M
    return (minx, miny, minx + TILE_SIZE_M, miny + TILE_SIZE_M)


def tiles_covering_utm(
    geom: BaseGeometry, epsg: int, max_tiles: int = MAX_TILES_PER_JOB
) -> list[TileId]:
    """Tiles whose interior overlaps the UTM geometry, ordered by row then col.

    Tiles that only touch the geometry's edge are left out.
    Raises TooManyTilesError as soon as more than max_tiles are found.
    """
    minx, miny, maxx, maxy = geom.bounds
    shapely.prepare(geom)
    tiles: list[TileId] = []
    for row in range(math.floor(miny / TILE_SIZE_M), math.floor(maxy / TILE_SIZE_M) + 1):
        for col in range(math.floor(minx / TILE_SIZE_M), math.floor(maxx / TILE_SIZE_M) + 1):
            tile = TileId(epsg, col, row)
            cell = box(*tile_bounds(tile))
            if geom.intersects(cell) and not geom.touches(cell):
                tiles.append(tile)
                if len(tiles) > max_tiles:
                    raise TooManyTilesError(f"polygon needs more than {max_tiles} tiles")
    return tiles


@dataclass(frozen=True)
class GridCover:
    """The tiles for one job: its UTM zone, the polygon in that zone, and the tiles."""

    epsg: int
    geom_utm: BaseGeometry
    tiles: list[TileId]


def tiles_covering(geom_wgs84: BaseGeometry, max_tiles: int = MAX_TILES_PER_JOB) -> GridCover:
    """Pick the UTM zone from the centroid, reproject, and list the tiles."""
    if geom_wgs84.is_empty:
        raise ValueError("empty geometry")
    centroid = geom_wgs84.centroid
    epsg = utm_epsg(centroid.x, centroid.y)
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True)

    def reproject(coords: NDArray[np.float64]) -> NDArray[np.float64]:
        x, y = to_utm.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    geom_utm = shapely.transform(geom_wgs84, reproject)
    return GridCover(epsg, geom_utm, tiles_covering_utm(geom_utm, epsg, max_tiles))


def tile_box_lonlat(tile: TileId) -> tuple[float, float, float, float]:
    """West, south, east and north of a box in degrees that holds the whole tile."""
    to_lonlat = Transformer.from_crs(tile.epsg, 4326, always_xy=True)
    west, south, east, north = to_lonlat.transform_bounds(*tile_bounds(tile))
    return west, south, east, north


def tiles_near(geom_wgs84: BaseGeometry, epsg: int, distance_m: float) -> list[TileId]:
    """Tiles within a distance of the geometry, in the UTM zone of an existing job."""
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True)
    utm = shapely.transform(
        geom_wgs84, lambda xy: np.column_stack(to_utm.transform(xy[:, 0], xy[:, 1]))
    )
    # Not limited: the geometry was checked when the job was made, and the margin is small.
    return tiles_covering_utm(shapely.buffer(utm, distance_m), epsg, max_tiles=10_000)
