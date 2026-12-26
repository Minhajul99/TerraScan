"""Neighbouring tiles share their downloads, and still get the same pixels (ADR 0032)."""

import threading
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pytest
import rasterio
from affine import Affine
from pystac import Asset, Item
from shapely.geometry import box, mapping

from terrascan.grid.tiling import TileId, group_of, tile_bounds
from terrascan.pipeline.shared import MARGIN_PX, SharedImages
from terrascan.pipeline.source import PlanetaryComputerSource, tile_geobox
from terrascan.worker.group import group_area

TILES = [TileId(32622, col, 2071) for col in (132, 133)]
AREA = group_area(TILES)
SENSED = datetime(2025, 8, 1, tzinfo=UTC)


@pytest.fixture
def image(tmp_path: Path) -> str:
    """A noisy 20 m image that reaches 5 km past the group on every side."""
    left, bottom, right, top = AREA.extent.boundingbox
    shape = (int((top - bottom + 10_000) / 20), int((right - left + 10_000) / 20))
    path = tmp_path / "scene.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=shape[1],
        height=shape[0],
        count=1,
        dtype="uint16",
        crs="EPSG:32622",
        transform=Affine(20, 0, left - 5000, 0, -20, top + 5000),
        nodata=0,
    ) as out:
        out.write(np.random.default_rng(1).integers(1, 9000, shape, np.uint16), 1)
    return path.as_posix()


def item(href: str) -> Item:
    outline = AREA.extent.to_crs("EPSG:4326").geom.buffer(0.01)
    found = Item(
        id="scene",
        geometry=mapping(outline),
        bbox=list(outline.bounds),
        datetime=SENSED,
        properties={
            "proj:code": "EPSG:32622",
            "s2:datatake_id": "x",
            "s2:processing_baseline": "05.11",
        },
    )
    for band in ("B02", "SCL"):
        found.add_asset(band, Asset(href, media_type="image/tiff; application=geotiff"))
    return found


def test_a_group_is_a_square_that_holds_the_tile() -> None:
    group = group_of(TileId(32622, 133, 2071))
    assert len(set(group)) == 16
    assert (min(group), max(group)) == (TileId(32622, 132, 2068), TileId(32622, 135, 2071))
    assert all(group_of(tile) == group for tile in group)


def test_the_area_of_a_group_holds_every_halo() -> None:
    minx, miny, _, _ = tile_bounds(TILES[0])
    _, _, maxx, maxy = tile_bounds(TILES[1])
    assert tuple(AREA.extent.boundingbox) == (minx - 320, miny - 320, maxx + 320, maxy + 320)
    assert AREA.shape == (320, 576)


def test_shared_images_are_the_same_as_direct_ones(
    image: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[object] = []

    def ask(_: object, collection: str, *__: object) -> list[Item]:
        asked.append(collection)
        return [item(image)]

    monkeypatch.setattr(PlanetaryComputerSource, "_ask", ask)
    days = date(2025, 8, 1), date(2025, 8, 9)
    direct = PlanetaryComputerSource(s2_bands=("B02",))
    progress: list[int] = []
    shared = SharedImages(AREA, {}, lambda: progress.append(1))
    together = PlanetaryComputerSource(s2_bands=("B02",), shared=shared)
    for tile in TILES:
        want = direct.load_s2(tile_geobox(tile), *days)
        got = together.load_s2(tile_geobox(tile), *days)
        assert want.bands["B02"].any()
        np.testing.assert_array_equal(got.bands["B02"], want.bands["B02"])
        np.testing.assert_array_equal(got.scl, want.scl)
    assert len(asked) == 2 + 1  # each tile alone, and the group once
    assert len(progress) == 1  # both bands are the same file here
    shared.close()


def test_a_copy_has_only_the_part_of_the_group(image: str) -> None:
    shared = SharedImages(AREA, {})
    with rasterio.open(shared.fetch([image])[image]) as copy, rasterio.open(image) as whole:
        assert copy.width == 576 // 2 + 2 * MARGIN_PX + 1
        assert copy.width < whole.width
    shared.close()


def test_a_file_elsewhere_keeps_its_address(image: str) -> None:
    far = SharedImages(group_area([TileId(32622, 200, 2071)]), {})
    assert far.fetch([image]) == {image: image}


def test_threads_that_ask_together_download_once() -> None:
    shared = SharedImages(AREA, {})
    start, calls = threading.Barrier(4), []

    def ask() -> list[Item]:
        calls.append(1)
        return []

    def one() -> None:
        start.wait()
        shared.search("key", ask)

    threads = [threading.Thread(target=one) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1


def test_a_failed_download_is_tried_again() -> None:
    shared = SharedImages(AREA, {})
    answers: list[Callable[[], list[Item]]] = [lambda: 1 / 0, list]  # type: ignore[list-item, return-value]
    with pytest.raises(ZeroDivisionError):
        shared.search("key", answers[0])
    assert shared.search("key", answers[1]) == []


def test_a_tile_gets_only_the_items_that_touch_it(monkeypatch: pytest.MonkeyPatch) -> None:
    west = tile_geobox(TILES[0]).extent.to_crs("EPSG:4326").geom.bounds
    small = box(west[0] - 0.01, west[1], west[0] + 0.001, west[3])
    items = [Item("west", mapping(small), list(small.bounds), SENSED, {})]
    monkeypatch.setattr(PlanetaryComputerSource, "_ask", lambda *_: items)
    source = PlanetaryComputerSource(shared=SharedImages(AREA, {}))
    days = date(2025, 8, 1), date(2025, 8, 9)
    found = [source._search("c", tile_geobox(t), *days, {}) for t in TILES]
    assert [len(f) for f in found] == [1, 0]
