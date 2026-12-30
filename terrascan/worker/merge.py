"""Merge the tiles of a job into one map per layer and count the areas (spec §10.5)."""

from collections.abc import Collection, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from typing import Any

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
from terrascan.pipeline.storage import COG_OPTIONS, Layer, job_path, open_storage

CLASSES = (1, 2, 3, 4, 5)
SURE_PERCENT = 50  # below it a pixel is uncertain
FOREST = 10  # WorldCover class "tree cover"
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
    land: str | None = None  # WorldCover classes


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
    # (WorldCover class, severity class): (area, uncertain area) in km2. Only what is there.
    land: dict[tuple[int, int], tuple[float, float]] = field(default_factory=dict)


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
    if _has_land(spec):
        yield "forest"


def _has_land(spec: MergeSpec) -> bool:
    """Results from before ADR 0031 do not have the kind of land."""
    return all(t.land is not None for t in spec.tiles)


def mosaic_grid(tiles: Collection[TileId], epsg: int) -> dict[str, Any]:
    """Profile of an empty raster over all tiles, one block for each tile."""
    bounds = np.array([tile_bounds(t) for t in tiles])
    left, bottom = bounds[:, :2].min(axis=0)
    right, top = bounds[:, 2:].max(axis=0)
    return {
        "driver": "GTiff",
        "count": 2,
        "dtype": "uint8",
        "nodata": 0,
        "crs": f"EPSG:{epsg}",
        "transform": Affine(PIXEL_SIZE_M, 0, left, 0, -PIXEL_SIZE_M, top),
        "width": round((right - left) / PIXEL_SIZE_M),
        "height": round((top - bottom) / PIXEL_SIZE_M),
        "tiled": True,
        "blockxsize": TILE_SIZE_PX,
        "blockysize": TILE_SIZE_PX,
        "SPARSE_OK": True,  # a long thin job has far more empty tiles than full ones
    }


def place_of(tile: TileId, profile: dict[str, Any]) -> PixelWindow:
    """Where a tile lies in the mosaic."""
    minx, _, _, maxy = tile_bounds(tile)
    column = round((minx - profile["transform"].c) / PIXEL_SIZE_M)
    row = round((profile["transform"].f - maxy) / PIXEL_SIZE_M)
    return PixelWindow(column, row, TILE_SIZE_PX, TILE_SIZE_PX)


def merge_rasters(spec: MergeSpec) -> MergeOutput:
    """Write jobs/{id}/{layer}.tif. A missing tile stays empty.

    Classes are clipped to the area. Photos are not: the surroundings help to compare them.
    The forest layer is the best-available one, only where there are trees.
    """
    storage = open_storage(spec.storage)
    area = shapely.from_wkb(spec.area_wkb)
    tiles = {TileId.parse(t.tile_id): t for t in spec.tiles}
    profile = mosaic_grid(tiles, spec.epsg)
    counts = np.zeros((2, 256, max(CLASSES) + 1), np.int64)  # unsure, land, severity class
    has_land = _has_land(spec)

    def read(files: TileFiles, layer: Layer) -> tuple[NDArray[np.uint8], NDArray[np.uint8] | None]:
        """The layer of a tile, and the kind of land where it is needed."""
        path = files.best if layer == "forest" else getattr(files, layer)
        needed = files.land is not None and has_land and layer in ("best", "forest")
        land = storage.read_raster(files.land)[0] if needed and files.land else None
        return storage.read_raster(path), land

    layers = list(_layers(spec))
    for layer in layers:
        if layer != "forest" and any(getattr(t, layer) is None for t in tiles.values()):
            raise RuntimeError(f"a tile has no {layer} layer")

    def write(layer: Layer, readers: ThreadPoolExecutor) -> list[tuple[int, bytes]]:
        """Write the map of one layer. The best-available one also gives counts and polygons."""
        polygons: list[tuple[int, bytes]] = []
        with storage.writing(job_path(spec.job_id, layer)) as final, MemoryFile() as memory:
            bands = 3 if layer in PHOTOS else 2
            with memory.open(**profile | {"count": bands}) as out:
                found = readers.map(partial(read, layer=layer), tiles.values())
                for tile, (raw, land) in zip(tiles, found, strict=True):
                    data = raw if layer in PHOTOS else _clipped(raw, tile, area)
                    if layer == "forest":
                        data = np.where(land == FOREST, data, 0).astype(np.uint8)
                    out.write(data, window=place_of(tile, profile))
                    if layer == "best":
                        unsure = (data[1] < SURE_PERCENT).astype(np.intp)
                        kind = np.zeros_like(data[0]) if land is None else land
                        np.add.at(counts, (unsure, kind, data[0]), 1)
            with memory.open() as mosaic:
                if layer == "best":
                    polygons = severity_polygons(mosaic.read(1), mosaic.transform, spec.epsg)
                rasterio.shutil.copy(mosaic, final, **COG_OPTIONS)
        return polygons

    # Opening a file on network storage is mostly waiting, so read several at once. The layers
    # do not need each other, so they are written at the same time (T-9.4).
    with ThreadPoolExecutor(READERS) as readers, ThreadPoolExecutor(len(layers)) as writers:
        found = writers.map(partial(write, readers=readers), layers)
        polygons = [polygon for of_layer in found for polygon in of_layer]
    return MergeOutput(
        {layer: job_path(spec.job_id, layer) for layer in layers},
        {c: _areas(counts[:, :, c].sum(axis=1)) for c in CLASSES},
        polygons,
        {
            (int(kind), int(c)): _areas(counts[:, kind, c])
            for kind, c in np.argwhere(counts.any(axis=0))
            if kind and c
        },
    )


def _areas(pixels: NDArray[np.int64]) -> tuple[float, float]:
    """Area and uncertain area in km2."""
    return float(pixels[0] * PIXEL_KM2), float(pixels[1] * PIXEL_KM2)


def _clipped(data: NDArray[np.uint8], tile: TileId, area: shapely.Geometry) -> NDArray[np.uint8]:
    """Zero outside the area. A pixel is inside when its centre is."""
    minx, _, _, maxy = tile_bounds(tile)
    outside = geometry_mask(
        [area], data.shape[1:], Affine(PIXEL_SIZE_M, 0, minx, 0, -PIXEL_SIZE_M, maxy)
    )
    return np.where(outside, 0, data).astype(np.uint8)
