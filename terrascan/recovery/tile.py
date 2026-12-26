"""Vegetation of one tile in one summer (spec §8.4, ADR 0024)."""

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from affine import Affine
from numpy.typing import NDArray
from pyproj import Transformer
from rasterio.features import geometry_mask, sieve
from scipy.ndimage import distance_transform_edt  # type: ignore[import-untyped]

from terrascan.exposure.polygons import BURNED
from terrascan.grid.tiling import PIXEL_SIZE_M, TILE_SIZE_PX, TileId, tile_bounds
from terrascan.pipeline.indices import nbr, ndvi
from terrascan.pipeline.source import ImageSource, PlanetaryComputerSource, tile_geobox
from terrascan.pipeline.storage import Storage, tile_path
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import summer
from terrascan.worker.merge import SURE_PERCENT
from terrascan.worker.tile import CORE, CachedComposite, Composites

logger = logging.getLogger(__name__)

RING_M = (500.0, 2000.0)  # distance of the control ring from the burned area
MARGIN_PX = int(RING_M[1] / PIXEL_SIZE_M)
MIN_PATCH_PX = 100  # 1 ha. Smaller burned specks do not push the ring away.
FOREST = 10  # ESA WorldCover "tree cover"
CONTROL = 0  # the key of the ring among the classes
BANDS_NEEDED = ("B02", "B04", "B08", "B12")  # smoke, NDVI and NBR. Four of ten load faster.
NBR_SCALE = 10_000
NO_NBR = -32768  # not burned, or no clear view

Mask = NDArray[np.bool_]


@dataclass(frozen=True)
class RecoverySpec:
    """Everything that decides the result of a tile and year."""

    tile_id: str
    year: int
    burn_map: str
    fires: tuple[bytes, ...]
    pipeline_version: str
    cached: tuple[CachedComposite, ...]
    storage: str
    today: date


@dataclass(frozen=True)
class Sums:
    """Sums and not means, so that tiles can be added up."""

    pixels: int
    valid: int
    ndvi: float
    nbr: float


@dataclass(frozen=True)
class RecoveryOutput:
    groups: dict[int, Sums]  # by class, and CONTROL
    newest: date | None
    new_composites: tuple[CachedComposite, ...] = ()
    cached_composites: int = 0
    seconds: float = field(default=0.0, compare=False)
    nbr_path: str | None = None  # NBR of the burned pixels, for the map (ADR 0033)

    def stats(self) -> dict[str, Any]:
        """For job_tiles.stats."""
        return {
            "newest": self.newest.isoformat() if self.newest else None,
            "nbr": self.nbr_path,
            "groups": {str(k): [s.pixels, s.valid, s.ndvi, s.nbr] for k, s in self.groups.items()},
        }


def _nbr_path(spec: RecoverySpec, tile: TileId) -> str:
    """The same inputs always give the same path."""
    key = json.dumps([spec.tile_id, spec.year, spec.burn_map, spec.pipeline_version])
    return tile_path(tile, hashlib.sha256(key.encode()).hexdigest()[:32], "nbr")


def groups_of(burn_map: NDArray[np.uint8], forest: Mask, known_fires: Mask) -> dict[int, Mask]:
    """Pixels of each burned class, and of the control ring.

    burn_map has MARGIN_PX more pixels on every side than the masks: the burned area next door
    decides where the ring is. The ring is forest that is not in any known fire. That matters
    where the user's area ends inside a burn, because the map does not show the rest of it.
    """
    classes, certainty = burn_map
    burned = np.isin(classes, BURNED)
    large = sieve(burned.astype(np.uint8), MIN_PATCH_PX, connectivity=8).astype(np.bool_) & burned
    core = slice(MARGIN_PX, -MARGIN_PX)
    if large.any():
        distance = distance_transform_edt(~large, sampling=PIXEL_SIZE_M)[core, core]
    else:
        distance = np.full(forest.shape, np.inf)
    ring = (distance >= RING_M[0]) & (distance <= RING_M[1]) & ~burned[core, core]
    sure = certainty[core, core] >= SURE_PERCENT
    found = {c: (classes[core, core] == c) & sure for c in BURNED}
    return {CONTROL: ring & forest & ~known_fires, **found}


def _known_fires(spec: RecoverySpec, tile: TileId) -> Mask:
    size = (TILE_SIZE_PX, TILE_SIZE_PX)
    if not spec.fires:
        return np.zeros(size, np.bool_)
    to_utm = Transformer.from_crs(4326, tile.epsg, always_xy=True)
    shapes = shapely.transform(
        shapely.from_wkb(list(spec.fires)),
        lambda xy: np.column_stack(to_utm.transform(xy[:, 0], xy[:, 1])),
    )
    minx, _, _, maxy = tile_bounds(tile)
    transform = Affine(PIXEL_SIZE_M, 0, minx, 0, -PIXEL_SIZE_M, maxy)
    return np.asarray(geometry_mask(list(shapes), size, transform, invert=True), np.bool_)


def process_year(spec: RecoverySpec, source: ImageSource | None = None) -> RecoveryOutput:
    """Sums of NDVI and NBR over the burned classes and the control ring of a tile."""
    started = time.perf_counter()
    if spec.pipeline_version != PIPELINE_VERSION:
        raise RuntimeError(
            f"the job needs pipeline {spec.pipeline_version}, this worker has {PIPELINE_VERSION}"
        )
    source = source or PlanetaryComputerSource()
    storage = Storage(Path(spec.storage))
    tile = TileId.parse(spec.tile_id)
    minx, miny, maxx, maxy = tile_bounds(tile)
    margin = RING_M[1]
    burn_map = storage.read_box(
        spec.burn_map, (minx - margin, miny - margin, maxx + margin, maxy + margin)
    )
    everywhere = np.ones((TILE_SIZE_PX, TILE_SIZE_PX), np.bool_)
    if not any(mask.any() for mask in groups_of(burn_map, everywhere, ~everywhere).values()):
        return RecoveryOutput({}, None, seconds=time.perf_counter() - started)

    geobox = tile_geobox(tile)
    forest = source.load_worldcover(geobox)[CORE, CORE] == FOREST
    groups = groups_of(burn_map, forest, _known_fires(spec, tile))
    if not any(mask.any() for mask in groups.values()):
        return RecoveryOutput({}, None, seconds=time.perf_counter() - started)

    composites = Composites(spec, source, storage, tile, geobox)
    view, entry = composites.optical(summer(spec.year))
    red, nir, swir = (view.reflectance(b)[CORE, CORE] for b in ("B04", "B08", "B12"))
    greenness, burn_ratio = ndvi(nir, red), nbr(nir, swir)
    clear = np.isfinite(greenness) & np.isfinite(burn_ratio) & ~view.smoke_suspect[CORE, CORE]
    sums = {}
    for name, mask in groups.items():
        usable = mask & clear
        if mask.any():
            sums[name] = Sums(
                int(mask.sum()),
                int(usable.sum()),
                float(greenness[usable].sum(dtype=np.float64)),
                float(burn_ratio[usable].sum(dtype=np.float64)),
            )
    core = slice(MARGIN_PX, -MARGIN_PX)
    burned = np.isin(burn_map[0][core, core], BURNED)
    nbr_path = None
    if burned.any():
        nbr_path = _nbr_path(spec, tile)
        shown = np.full(burned.shape, NO_NBR, np.int16)
        seen = burned & clear
        shown[seen] = np.rint(np.clip(burn_ratio[seen], -1, 1) * NBR_SCALE)
        storage.write_raster(
            nbr_path, shown[np.newaxis], tile_geobox(tile, halo_px=0), nodata=NO_NBR
        )
    return RecoveryOutput(
        sums,
        entry.newest,
        tuple(composites.made),
        composites.hits,
        time.perf_counter() - started,
        nbr_path,
    )
