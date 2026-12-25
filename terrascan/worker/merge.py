"""Merge the tiles of a job into one map per layer and count the areas (spec §10.5)."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import rasterio
import rasterio.shutil
import shapely
from affine import Affine
from numpy.typing import NDArray
from rasterio.features import geometry_mask
from rasterio.io import MemoryFile
from rasterio.windows import Window as PixelWindow

from terrascan.exposure.polygons import severity_polygons
from terrascan.grid.tiling import PIXEL_SIZE_M, TILE_SIZE_PX, TileId, tile_bounds
from terrascan.pipeline.storage import COG_OPTIONS, Layer, Storage, job_path

CLASSES = (1, 2, 3, 4, 5)
SURE_PERCENT = 50  # below it a pixel is uncertain
PIXEL_KM2 = PIXEL_SIZE_M**2 / 1e6
READERS = 16  # files read at the same time


@dataclass(frozen=True)
class TileFiles:
    tile_id: str
    severity: str | None
    radar: str | None
    best: str
    source: str
    before: str | None = None
    after: str | None = None


@dataclass(frozen=True)
class MergeSpec:
    job_id: str
    epsg: int
    area_wkb: bytes  # in the job's UTM zone
    tiles: tuple[TileFiles, ...]  # finished tiles only
    sensors: tuple[str, ...]
    storage: str


@dataclass(frozen=True)
class MergeOutput:
    paths: dict[Layer, str]
    stats: dict[int, tuple[float, float]]  # class: (area, uncertain area) in km2
    polygons: list[tuple[int, bytes]] = field(default_factory=list)  # burned classes, lon/lat


PHOTOS: tuple[Layer, ...] = ("before", "after")


def _layers(spec: MergeSpec) -> Iterator[Layer]:
    if "s2" in spec.sensors:
        yield "severity"
    if "s1" in spec.sensors:
        yield "radar"
    yield "best"
    yield "source"
    if "s2" in spec.sensors:
        # Results from before there were photos do not have them.
        yield from (p for p in PHOTOS if all(getattr(t, p) is not None for t in spec.tiles))


def merge_rasters(spec: MergeSpec) -> MergeOutput:
    """Write jobs/{id}/{layer}.tif. A missing tile stays empty.

    Classes are clipped to the area. Photos are not: the surroundings help to compare them.
    """
    storage = Storage(Path(spec.storage))
    area = shapely.from_wkb(spec.area_wkb)
    tiles = {TileId.parse(t.tile_id): t for t in spec.tiles}
    bounds = np.array([tile_bounds(t) for t in tiles])
    left, bottom = bounds[:, :2].min(axis=0)
    right, top = bounds[:, 2:].max(axis=0)
    profile = {
        "driver": "GTiff",
        "count": 2,
        "dtype": "uint8",
        "nodata": 0,
        "crs": f"EPSG:{spec.epsg}",
        "transform": Affine(PIXEL_SIZE_M, 0, left, 0, -PIXEL_SIZE_M, top),
        "width": round((right - left) / PIXEL_SIZE_M),
        "height": round((top - bottom) / PIXEL_SIZE_M),
        "tiled": True,
        "blockxsize": TILE_SIZE_PX,
        "blockysize": TILE_SIZE_PX,
        "compress": "DEFLATE",
        "SPARSE_OK": True,  # a long thin job has far more empty tiles than full ones
    }
    counts = np.zeros((2, max(CLASSES) + 1), np.int64)
    paths: dict[Layer, str] = {}
    polygons: list[tuple[int, bytes]] = []
    for layer in _layers(spec):
        paths[layer] = job_path(spec.job_id, layer)
        final = storage.temporary(paths[layer])
        files = {tile: getattr(t, layer) for tile, t in tiles.items()}
        if None in files.values():
            raise RuntimeError(f"a tile has no {layer} layer")
        try:
            # Opening a file on network storage is mostly waiting, so read several at once.
            with MemoryFile() as memory, ThreadPoolExecutor(READERS) as pool:
                bands = 3 if layer in PHOTOS else 2
                with memory.open(**profile | {"count": bands}) as out:
                    for tile, raw in zip(
                        files, pool.map(storage.read_raster, files.values()), strict=True
                    ):
                        data = raw if layer in PHOTOS else _clipped(raw, tile, area)
                        minx, _, _, maxy = tile_bounds(tile)
                        column = round((minx - left) / PIXEL_SIZE_M)
                        row = round((top - maxy) / PIXEL_SIZE_M)
                        out.write(data, window=PixelWindow(column, row, TILE_SIZE_PX, TILE_SIZE_PX))
                        if layer == "best":
                            sure = data[1] >= SURE_PERCENT
                            for index, group in enumerate((sure, ~sure)):
                                counts[index] += np.bincount(
                                    data[0][group], minlength=counts.shape[1]
                                )
                with memory.open() as mosaic:
                    if layer == "best":
                        polygons = severity_polygons(mosaic.read(1), mosaic.transform, spec.epsg)
                    rasterio.shutil.copy(mosaic, final, **COG_OPTIONS)
            final.replace(storage.resolve(paths[layer]))
        finally:
            final.unlink(missing_ok=True)
    return MergeOutput(
        paths,
        {c: (counts[0, c] * PIXEL_KM2, counts[1, c] * PIXEL_KM2) for c in CLASSES},
        polygons,
    )


def _clipped(data: NDArray[np.uint8], tile: TileId, area: shapely.Geometry) -> NDArray[np.uint8]:
    """Zero outside the area. A pixel is inside when its centre is."""
    minx, _, _, maxy = tile_bounds(tile)
    outside = geometry_mask(
        [area], data.shape[1:], Affine(PIXEL_SIZE_M, 0, minx, 0, -PIXEL_SIZE_M, maxy)
    )
    return np.where(outside, 0, data).astype(np.uint8)
