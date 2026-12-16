"""Tile grid: UTM zone choice, tile ID <-> bounds, tiles covering a polygon (spec §4)."""

from terrascan.grid.tiling import (
    MAX_TILES_PER_JOB,
    PIXEL_SIZE_M,
    TILE_SIZE_M,
    TILE_SIZE_PX,
    GridCover,
    TileId,
    TooManyTilesError,
    tile_at,
    tile_bounds,
    tiles_covering,
    tiles_covering_utm,
    utm_epsg,
)

__all__ = [
    "MAX_TILES_PER_JOB",
    "PIXEL_SIZE_M",
    "TILE_SIZE_M",
    "TILE_SIZE_PX",
    "GridCover",
    "TileId",
    "TooManyTilesError",
    "tile_at",
    "tile_bounds",
    "tiles_covering",
    "tiles_covering_utm",
    "utm_epsg",
]
