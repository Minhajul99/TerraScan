"""One map per year of how green the burned ground is again (ADR 0033)."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio.shutil
from numpy.typing import NDArray
from rasterio.io import MemoryFile

from terrascan.grid.tiling import TileId
from terrascan.pipeline.storage import COG_OPTIONS, Storage, recovery_path
from terrascan.recovery.series import MIN_CONTROL_NBR
from terrascan.recovery.tile import NBR_SCALE, NO_NBR
from terrascan.worker.merge import mosaic_grid, place_of

# Lower ends of the classes 2 to 4, as a share of the NBR of the forest nearby.
STEPS = (0.3, 0.6, 0.9)


@dataclass(frozen=True)
class YearTiles:
    year: int
    control_nbr: float  # mean NBR of the control forest in this summer
    tiles: tuple[tuple[str, str], ...]  # tile ID and path


@dataclass(frozen=True)
class RecoveryMapSpec:
    job_id: str
    epsg: int
    years: tuple[YearTiles, ...]
    storage: str


def greenness_class(nbr: NDArray[np.int16], control_nbr: float) -> NDArray[np.uint8]:
    """1 to 4, the higher the closer to the forest nearby. 0 without a clear view."""
    share = nbr.astype(np.float32) / NBR_SCALE / control_nbr
    classes = 1 + np.digitize(share, STEPS)
    return np.where(nbr == NO_NBR, 0, classes).astype(np.uint8)


def draw_maps(spec: RecoveryMapSpec) -> dict[int, str]:
    """Write jobs/{id}/recovery-{year}.tif, and return the path of each year.

    A year without enough control forest has nothing to compare with, and gets no map.
    """
    storage = Storage(Path(spec.storage))
    paths = {}
    for part in spec.years:
        if not part.tiles or part.control_nbr < MIN_CONTROL_NBR:
            continue
        tiles = {TileId.parse(name): path for name, path in part.tiles}
        profile = mosaic_grid(tiles, spec.epsg) | {"count": 1}
        path = recovery_path(spec.job_id, part.year)
        final = storage.temporary(path)
        try:
            with MemoryFile() as memory:
                with memory.open(**profile) as out:
                    for tile, source in tiles.items():
                        nbr = storage.read_raster(source)[0]
                        classes = greenness_class(nbr, part.control_nbr)
                        out.write(classes, 1, window=place_of(tile, profile))
                with memory.open() as mosaic:
                    rasterio.shutil.copy(mosaic, final, **COG_OPTIONS)
            final.replace(storage.resolve(path))
        finally:
            final.unlink(missing_ok=True)
        paths[part.year] = path
    return paths
