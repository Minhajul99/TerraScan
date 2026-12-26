"""Process neighbouring tiles together, so that they share their downloads (ADR 0032).

This runs in a process of its own (terrascan/pipeline/isolate.py). It has no database access.
"""

import os
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import dataclass

from affine import Affine
from odc.geo.geobox import GeoBox

from terrascan.grid.tiling import PIXEL_SIZE_M, TileId
from terrascan.logs import job_context, setup_logging
from terrascan.pipeline.s2 import BANDS
from terrascan.pipeline.shared import SharedImages
from terrascan.pipeline.source import GDAL_HTTP_OPTIONS, PlanetaryComputerSource, tile_geobox
from terrascan.recovery.tile import BANDS_NEEDED, RecoveryOutput, RecoverySpec, process_year
from terrascan.worker.tile import TileOutput, TileSpec, process_tile

TILES_AT_ONCE = 4  # threads of one group. The images are in memory by then, so it is computing.
BLOCK_CACHE = "128"  # MB. GDAL would take 5% of the memory of the machine, for each process.

Spec = TileSpec | RecoverySpec
Output = TileOutput | RecoveryOutput


@dataclass(frozen=True)
class TileFailure:
    """One tile did not work. The others of its group go on."""

    reason: str


def group_area(tiles: Sequence[TileId]) -> GeoBox:
    """The pixel grid that holds every tile with its halo."""
    boxes = [tile_geobox(tile).extent.boundingbox for tile in tiles]
    left, bottom = min(b.left for b in boxes), min(b.bottom for b in boxes)
    right, top = max(b.right for b in boxes), max(b.top for b in boxes)
    size = round((top - bottom) / PIXEL_SIZE_M), round((right - left) / PIXEL_SIZE_M)
    affine = Affine(PIXEL_SIZE_M, 0, left, 0, -PIXEL_SIZE_M, top)
    return GeoBox(size, affine, f"EPSG:{tiles[0].epsg}")


def process_group(
    alive: Callable[[], None], specs: Sequence[Spec], job_id: str
) -> Iterator[tuple[int, Output | TileFailure]]:
    """The position and the result of each tile, as soon as it is finished.

    All specs belong to one job, and for recovery to one year. alive is called after every
    download, so a slow connection does not look like a process that hangs.
    """
    os.environ.setdefault("GDAL_CACHEMAX", BLOCK_CACHE)
    setup_logging()
    area = group_area([TileId.parse(spec.tile_id) for spec in specs])
    bands = BANDS_NEEDED if isinstance(specs[0], RecoverySpec) else BANDS

    def one(spec: Spec) -> Output | TileFailure:
        with job_context(job_id):
            try:
                if isinstance(spec, RecoverySpec):
                    return process_year(spec, source)
                return process_tile(spec, source)
            except Exception as error:
                return TileFailure(f"{type(error).__name__}: {error}")

    with (
        closing(SharedImages(area, GDAL_HTTP_OPTIONS, alive)) as shared,
        ThreadPoolExecutor(TILES_AT_ONCE, thread_name_prefix="tile") as pool,
    ):
        source = PlanetaryComputerSource(s2_bands=bands, shared=shared)
        places = {pool.submit(one, spec): place for place, spec in enumerate(specs)}
        for future in as_completed(places):
            yield places[future], future.result()
