"""Where the pipeline keeps its files (spec §10.6).

A folder on this machine, or a container in Azure Blob Storage (ADR 0035). The database holds
paths relative to it, and every path is made here from checked parts, never from user input.
"""

import re
import shutil
import tempfile
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from functools import lru_cache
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
# Only Azure, over HTTPS and without a signature: our token is sent to this address.
CONTAINER_URL = r"https://[a-z0-9]{3,24}\.blob\.core\.windows\.net/[a-z0-9][a-z0-9-]{2,62}"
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


def job_folder(job_id: uuid.UUID) -> str:
    return f"jobs/{job_id}"


def job_path(job_id: str, layer: Layer) -> str:
    return f"jobs/{job_id}/{layer}.tif"


def recovery_path(job_id: str, year: int) -> str:
    return f"jobs/{job_id}/recovery-{year:04d}.tif"


def model_path(version: str) -> str:
    return f"models/{version}/model.onnx"


def weights_path(version: str) -> str:
    return f"models/{version}/weights.pt"


def checked(path: str) -> str:
    """The same path. Refuses anything that could leave the storage."""
    if not _PATH.fullmatch(path):
        raise ValueError(f"not a storage path: {path!r}")
    return path


class Storage(ABC):
    @abstractmethod
    def writing(self, path: str) -> AbstractContextManager[Path]:
        """A local file to write. It gets its place at the end, unless there was an error.

        Readers see all of it or nothing.
        """

    @abstractmethod
    def opened(self, path: str) -> AbstractContextManager[rasterio.DatasetReader]:
        """A raster to read."""

    @abstractmethod
    def fetch(self, path: str, sha256: str) -> Path:
        """A local file, for example a model. The caller still has to check its sha256."""

    @abstractmethod
    def finished(self, path: str) -> Path:
        """A local copy of a file that never changes again, to read many times."""

    @abstractmethod
    def remove_job(self, job_id: uuid.UUID) -> None:
        """Every file of one job. It is no error when some or all are gone already."""

    def write_raster(
        self, path: str, data: NDArray[Any], geobox: GeoBox, nodata: float | None
    ) -> None:
        """Write a (band, y, x) array as a cloud-optimised GeoTIFF."""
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
        with self.writing(path) as part, MemoryFile() as memory:
            with memory.open(**profile) as file:
                file.write(data)
            with memory.open() as file:
                rasterio.shutil.copy(file, part, **COG_OPTIONS)

    def read_box(self, path: str, bounds: tuple[float, float, float, float]) -> NDArray[Any]:
        """The part of a raster inside bounds (in its own CRS), 0 where it has no data."""
        with self.opened(path) as file:
            window = from_bounds(*bounds, transform=file.transform)
            data: NDArray[Any] = file.read(
                window=window.round_offsets().round_lengths(), boundless=True, fill_value=0
            )
        return data

    def read_raster(self, path: str) -> NDArray[Any]:
        with self.opened(path) as file:
            data: NDArray[Any] = file.read()
        return data


@dataclass(frozen=True)
class FolderStorage(Storage):
    root: Path

    @contextmanager
    def writing(self, path: str) -> Iterator[Path]:
        final = self.root / checked(path)
        final.parent.mkdir(parents=True, exist_ok=True)
        part = final.with_name(f".{final.name}.{uuid.uuid4().hex}.part")
        try:
            yield part
            part.replace(final)
        finally:
            part.unlink(missing_ok=True)

    @contextmanager
    def opened(self, path: str) -> Iterator[rasterio.DatasetReader]:
        with rasterio.open(self.root / checked(path)) as file:
            yield file

    def fetch(self, path: str, sha256: str) -> Path:
        return self.finished(path)

    def finished(self, path: str) -> Path:
        file = self.root / checked(path)
        if not file.is_file():
            raise FileNotFoundError(path)
        return file

    def remove_job(self, job_id: uuid.UUID) -> None:
        folder = self.root / job_folder(job_id)
        if folder.exists():
            shutil.rmtree(folder)


@lru_cache(maxsize=1)
def _blob_storage(url: str) -> Storage:
    # Imported here, because local work does not need it.
    from terrascan.pipeline.blob import BlobStorage, Copies, container_client

    folder = Path(tempfile.gettempdir())
    return BlobStorage(
        container_client(url), folder / "terrascan-models", Copies(folder / "terrascan-files")
    )


def open_storage(location: str) -> Storage:
    """A folder, or the https address of a container in Azure Blob Storage."""
    if re.fullmatch(CONTAINER_URL, location):
        return _blob_storage(location)
    if "://" in location:
        raise ValueError("not the address of a container in Azure Blob Storage")
    return FolderStorage(Path(location))
