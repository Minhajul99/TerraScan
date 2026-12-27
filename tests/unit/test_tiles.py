"""Drawing map tiles (ADR 0038)."""

from pathlib import Path

import numpy as np
import pytest
import rasterio
from numpy.typing import NDArray
from odc.geo.geobox import GeoBox
from pyproj import Transformer
from rasterio.io import MemoryFile

from terrascan.api.tiles import HALF, draw, tile_box
from terrascan.pipeline.storage import FolderStorage

COLOURS = {1: "#5b9aa6", 2: "#f0c33c", 3: "#e9762b"}
WHERE = GeoBox.from_bbox((330_000, 5_280_000, 350_000, 5_300_000), "EPSG:32622", resolution=10)


def pixels(png: bytes | None) -> NDArray[np.uint8]:
    assert png is not None
    with MemoryFile(png) as memory, memory.open() as file:
        assert (file.driver, file.count, file.shape) == ("PNG", 4, (256, 256))
        data: NDArray[np.uint8] = file.read()
    return data


def tile_at(lon: float, lat: float, z: int) -> tuple[int, int, int]:
    x, y = Transformer.from_crs(4326, 3857, always_xy=True).transform(lon, lat)
    side = 2 * HALF / 2**z
    return z, int((x + HALF) // side), int((HALF - y) // side)


@pytest.fixture
def classes(tmp_path: Path) -> tuple[Path, NDArray[np.uint8]]:
    """Patches of 200 m with the classes 0 (nothing), 1, 2 and 3."""
    patches = np.random.default_rng(1).integers(0, 4, (100, 100), dtype=np.uint8)
    data = patches.repeat(20, axis=0).repeat(20, axis=1)
    storage = FolderStorage(tmp_path)
    storage.write_raster("a.tif", data[None], WHERE, nodata=0)
    return storage.finished("a.tif"), data


@pytest.mark.parametrize("z", [12, 14, 16])
def test_every_pixel_has_the_colour_of_its_place(
    classes: tuple[Path, NDArray[np.uint8]], z: int
) -> None:
    file, data = classes
    tile = tile_at(-53.13, 47.75, z)
    drawn = pixels(draw(file, *tile, COLOURS))
    west, _, _, north = tile_box(*tile)
    size = 2 * HALF / 2**z / 256
    middle = (np.arange(256) + 0.5) * size
    lon, lat = np.meshgrid(west + middle, north - middle)
    east, up = Transformer.from_crs(3857, 32622, always_xy=True).transform(lon, lat)
    column, row = ((east - 330_000) // 10).astype(int), ((5_300_000 - up) // 10).astype(int)
    inside = (column >= 0) & (row >= 0) & (column < 2000) & (row < 2000)
    assert inside.mean() > 0.3
    real = np.where(inside, data[row.clip(0, 1999), column.clip(0, 1999)], 0)
    expected = np.zeros((4, 256, 256), np.uint8)
    for value, colour in COLOURS.items():
        expected[:, real == value] = np.array([*bytes.fromhex(colour[1:]), 255])[:, None]
    # At the edge of a patch, rounding can take the pixel next to it.
    assert (drawn != expected).any(axis=0).mean() < 0.02


def test_a_photo_is_drawn_as_it_is(tmp_path: Path) -> None:
    data = np.empty((3, *WHERE.shape), np.uint8)
    data[:] = np.array([10, 120, 230])[:, None, None]
    data[:, :1000] = 0  # no picture in the north
    storage = FolderStorage(tmp_path)
    storage.write_raster("a.tif", data, WHERE, nodata=0)
    drawn = pixels(draw(storage.finished("a.tif"), *tile_at(-53.13, 47.75, 10), None))
    assert set(np.unique(drawn[3])) == {0, 255}
    there = drawn[:, drawn[3] == 255]
    assert np.abs(there.astype(int) - np.array([10, 120, 230, 255])[:, None]).max() <= 1


@pytest.mark.parametrize("tile", [(0, 0, 0), (1, 0, 0), (5, 11, 11)])
def test_the_whole_world_can_be_drawn(
    classes: tuple[Path, NDArray[np.uint8]], tile: tuple[int, int, int]
) -> None:
    png = draw(classes[0], *tile, COLOURS)
    assert png is None or pixels(png)[3].any()


def test_nothing_to_see(classes: tuple[Path, NDArray[np.uint8]]) -> None:
    assert draw(classes[0], 3, 0, 0, COLOURS) is None  # another part of the world
    assert draw(classes[0], *tile_at(-53.13, 47.75, 12), {9: "#ffffff"}) is None


def test_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(rasterio.errors.RasterioIOError):
        draw(tmp_path / "a.tif", 1, 0, 0, COLOURS)


def test_only_a_geotiff_is_opened(classes: tuple[Path, NDArray[np.uint8]], tmp_path: Path) -> None:
    """Another format could point to a file or address of its own."""
    other = tmp_path / "other.tif"
    other.write_text(
        '<VRTDataset rasterXSize="9" rasterYSize="9"><VRTRasterBand dataType="Byte" band="1">'
        f"<SimpleSource><SourceFilename>{classes[0]}</SourceFilename></SimpleSource>"
        "</VRTRasterBand></VRTDataset>"
    )
    with rasterio.open(other) as file:  # it is a file that the library would open
        assert file.driver == "VRT"
    with pytest.raises(rasterio.errors.RasterioIOError):
        draw(other, 0, 0, 0, COLOURS)
