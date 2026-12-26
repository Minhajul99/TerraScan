"""Download every part of an image once for a group of neighbouring tiles (ADR 0032).

The files of the archive have blocks of 5 to 10 km, and a tile is 2.56 km wide. Tiles that load
on their own download the same blocks again and again. Here the first tile that needs a file
fetches the part for the whole group. Every tile then reads from that copy in memory. The
pixels are the same ones, so the results do not change.
"""

import uuid
from collections.abc import Callable, Hashable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache, partial
from threading import Lock
from typing import Any

import planetary_computer  # type: ignore[import-untyped]
import rasterio
from odc.geo.geobox import GeoBox
from pystac import Item
from rasterio.io import MemoryFile
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds

DOWNLOADS = 32  # at the same time. It is mostly waiting.
MARGIN_PX = 16  # source pixels around the group, more than any resampling looks at
COPY_OPTIONS = {"driver": "GTiff", "tiled": True, "compress": "ZSTD", "zstd_level": 1}


@cache
def _downloads() -> ThreadPoolExecutor:
    """Never closed: on Windows the GDAL threads sometimes hang while they end (M1 review)."""
    return ThreadPoolExecutor(DOWNLOADS, thread_name_prefix="download")


def group_window(file: rasterio.DatasetReader, area: GeoBox) -> Window | None:
    """The pixels of a file that the group can need. None where they do not meet."""
    left, bottom, right, top = transform_bounds(area.crs, file.crs, *area.extent.boundingbox)
    exact = from_bounds(left, bottom, right, top, transform=file.transform)
    first_col = max(int(exact.col_off) - MARGIN_PX, 0)
    first_row = max(int(exact.row_off) - MARGIN_PX, 0)
    last_col = min(int(exact.col_off + exact.width) + 1 + MARGIN_PX, file.width)
    last_row = min(int(exact.row_off + exact.height) + 1 + MARGIN_PX, file.height)
    if last_col <= first_col or last_row <= first_row:
        return None
    return Window(first_col, first_row, last_col - first_col, last_row - first_row)


@dataclass
class SharedImages:
    """What the tiles of one group have downloaded so far. Safe for several threads."""

    area: GeoBox  # holds every tile of the group, with its halo
    options: dict[str, Any]  # for GDAL
    on_progress: Callable[[], None] = lambda: None  # after every file
    _lock: Lock = field(default_factory=Lock)
    _answers: dict[Hashable, Future[list[Item]]] = field(default_factory=dict)
    _copies: dict[str, Future[MemoryFile | None]] = field(default_factory=dict)

    def _once[T](
        self, found: dict[Any, Future[T]], key: Hashable, make: Callable[[], T]
    ) -> Future[T]:
        """The first caller makes it, the others wait. A failure is not kept."""
        with self._lock:
            future = found.get(key)
            if future is None or (future.done() and future.exception() is not None):
                future = found[key] = _downloads().submit(make)
        return future

    def search(self, key: Hashable, ask: Callable[[], list[Item]]) -> list[Item]:
        """The answer of the catalogue for the whole group."""
        return self._once(self._answers, key, ask).result()

    def fetch(self, urls: Iterable[str]) -> dict[str, str]:
        """Where the copy of each file is. A file outside the group keeps its own address."""
        waiting = {url: self._once(self._copies, url, partial(self._copy, url)) for url in urls}
        copies = {url: future.result() for url, future in waiting.items()}
        return {url: copy.name if copy else url for url, copy in copies.items()}

    def _copy(self, url: str) -> MemoryFile | None:
        with (
            rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", **self.options),
            rasterio.open(planetary_computer.sign(url)) as file,
        ):
            window = group_window(file, self.area)
            if window is None:
                return None
            data = file.read(window=window)
            profile = {
                "count": file.count,
                "dtype": file.dtypes[0],
                "crs": file.crs,
                "transform": file.window_transform(window),
                "nodata": file.nodata,
                "width": window.width,
                "height": window.height,
            }
        copy = MemoryFile(filename=f"{uuid.uuid4().hex}.tif")
        with copy.open(**COPY_OPTIONS, **profile) as out:
            out.write(data)
        self.on_progress()
        return copy

    def close(self) -> None:
        """Free the memory."""
        for future in self._copies.values():
            if future.done() and future.exception() is None and (copy := future.result()):
                copy.close()
        self._copies.clear()
