"""Where the pipeline keeps its files (spec §10.6).

A folder on this machine for now, Azure Blob in M8. The database holds paths relative to
the folder, and every path is made here from checked parts, never from user input.
"""

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import rasterio
import rasterio.shutil
from numpy.typing import NDArray
from odc.geo.geobox import GeoBox
from rasterio.io import MemoryFile
from rasterio.windows import from_bounds

from terrascan.grid.tiling import TileId
from terrascan.pipeline.windows import Window

Layer = Literal["severity", "radar", "best", "source", "before", "after", "forest"]  # of a job
TileLayer = Layer | Literal["land", "nbr"]
_PATH = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*")

COG_OPTIONS: dict[str, Any] = {
    "driver": "COG",
    "COMPRESS": "DEFLATE",
    "BLOCKSIZE": 512,
    "OVERVIEW_RESAMPLING": "NEAREST",
}


def composite_path(
    tile: TileId, sensor: Literal["s1", "s2"], window: Window, orbit: int | None, version: str
) -> str:
    dates = f"{window.start}_{window.end}"
    part = "" if sensor == "s2" else f"/{orbit if orbit is not None else 'mixed'}"
    return f"composites/{tile}/{sensor}/{dates}{part}/{version}/composite.tif"


def tile_path(tile: TileId, key: str, layer: TileLayer) -> str:
    return f"tiles/{tile}/{key}/{layer}.tif"


def job_path(job_id: str, layer: Layer) -> str:
    return f"jobs/{job_id}/{layer}.tif"


def recovery_path(job_id: str, year: int) -> str:
    return f"jobs/{job_id}/recovery-{year:04d}.tif"


def model_path(version: str) -> str:
    return f"models/{version}/model.onnx"


def weights_path(version: str) -> str:
    return f"models/{version}/weights.pt"


@dataclass(frozen=True)
class Storage:
    root: Path

    def resolve(self, path: str) -> Path:
        """The file of a stored path. Refuses anything that could leave the folder."""
        if not _PATH.fullmatch(path):
            raise ValueError(f"not a storage path: {path!r}")
        return self.root / path

    def temporary(self, path: str) -> Path:
        """A file next to the final one. Renaming it shows readers all of it or nothing."""
        final = self.resolve(path)
        final.parent.mkdir(parents=True, exist_ok=True)
        return final.with_name(f".{final.name}.{uuid.uuid4().hex}.part")

    def write_raster(
        self, path: str, data: NDArray[Any], geobox: GeoBox, nodata: float | None
    ) -> None:
        """Write a (band, y, x) array as a cloud-optimised GeoTIFF."""
        part = self.temporary(path)
        profile = {
            "driver": "GTiff",
            "count": data.shape[0],
            "height": data.shape[1],
            "width": data.shape[2],
            "dtype": data.dtype,
            "crs": str(geobox.crs),
            "transform": geobox.affine,
            "nodata": nodata,
        }
        try:
            with MemoryFile() as memory:
                with memory.open(**profile) as file:
                    file.write(data)
                with memory.open() as file:
                    rasterio.shutil.copy(file, part, **COG_OPTIONS)
            part.replace(self.resolve(path))
        finally:
            part.unlink(missing_ok=True)

    def read_box(self, path: str, bounds: tuple[float, float, float, float]) -> NDArray[Any]:
        """The part of a raster inside bounds (in its own CRS), 0 where it has no data."""
        with rasterio.open(self.resolve(path)) as file:
            window = from_bounds(*bounds, transform=file.transform)
            data: NDArray[Any] = file.read(
                window=window.round_offsets().round_lengths(), boundless=True, fill_value=0
            )
        return data

    def read_raster(self, path: str) -> NDArray[Any]:
        with rasterio.open(self.resolve(path)) as file:
            data: NDArray[Any] = file.read()
        return data
