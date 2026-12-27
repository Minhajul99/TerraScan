"""Draws the map tiles of our own result files (ADR 0038).

The file always comes from our database, never from a user (spec §15.4).
"""

import math
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds

SIZE = 256
WEB_MERCATOR = "EPSG:3857"
HALF = math.pi * 6378137  # half the width of the world, in metres of this projection


def tile_box(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """West, south, east and north of a map tile, in web mercator."""
    side = 2 * HALF / 2**z
    west, north = -HALF + x * side, HALF - y * side
    return west, north - side, west + side, north


def draw(file: Path, z: int, x: int, y: int, colours: Mapping[int, str] | None) -> bytes | None:
    """A PNG. None when there is nothing to see.

    colours gives the colour of each class, and other values are see-through. Without it the
    file is a photo of three bands.
    """
    west, south, east, north = box = tile_box(z, x, y)
    # Only this format: others can point to more files or to addresses.
    with rasterio.open(file, driver="GTiff") as source:
        w, s, e, n = transform_bounds(source.crs, WEB_MERCATOR, *source.bounds)
        if w >= east or e <= west or s >= north or n <= south:
            return None
        with WarpedVRT(
            source,
            crs=WEB_MERCATOR,
            transform=from_bounds(*box, SIZE, SIZE),
            width=SIZE,
            height=SIZE,
            # A class between two classes would be a wrong one.
            resampling=Resampling.bilinear if colours is None else Resampling.nearest,
        ) as view:
            if colours is None:
                picture = np.concatenate([view.read([1, 2, 3]), view.dataset_mask()[None]])
            else:
                picture = np.moveaxis(_table(colours)[view.read(1)], -1, 0)
    if not picture[3].any():
        return None
    with MemoryFile() as memory:
        # Little compression: it is faster, and the files stay small.
        with memory.open(
            driver="PNG", count=4, dtype="uint8", height=SIZE, width=SIZE, ZLEVEL=1
        ) as png:
            png.write(picture)
        return bytes(memory.read())


def _table(colours: Mapping[int, str]) -> np.ndarray[tuple[int, int], np.dtype[np.uint8]]:
    """Red, green, blue and opacity for each value of a byte."""
    table = np.zeros((256, 4), np.uint8)
    for value, colour in colours.items():
        table[value] = (*bytes.fromhex(colour.removeprefix("#")), 255)
    return table
