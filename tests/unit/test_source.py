"""Pixel grid, item selection and read timeouts. No network beyond this computer."""

import logging
import socket
import time
from datetime import UTC, datetime

import pytest
import rasterio
from pystac import Item
from shapely.geometry import box, mapping

from terrascan.grid.tiling import TileId, tile_bounds
from terrascan.logs import hide_signatures
from terrascan.pipeline.source import (
    GDAL_HTTP_OPTIONS,
    _pool,
    needed_items,
    tile_geobox,
)

TILE = TileId(32622, 133, 2071)


def test_tile_geobox_without_halo_matches_the_grid() -> None:
    geobox = tile_geobox(TILE, halo_px=0)
    assert geobox.shape == (256, 256)
    assert tuple(geobox.extent.boundingbox) == tile_bounds(TILE)


def test_tile_geobox_halo_adds_32_pixels_per_side() -> None:
    geobox = tile_geobox(TILE)
    minx, miny, maxx, maxy = tile_bounds(TILE)
    assert geobox.shape == (320, 320)
    expected = (minx - 320, miny - 320, maxx + 320, maxy + 320)
    assert tuple(geobox.extent.boundingbox) == expected
    assert geobox.resolution.x == 10
    assert geobox.resolution.y == -10


def item(item_id: str, left: float, right: float, epsg: int, sensed: str = "a") -> Item:
    area = box(left, 0, right, 1)
    return Item(
        id=item_id,
        geometry=mapping(area),
        bbox=list(area.bounds),
        datetime=datetime(2025, 8, 1, tzinfo=UTC),
        properties={"proj:code": f"EPSG:{epsg}", "pass": sensed},
    )


def kept(*items: Item) -> list[str]:
    area = box(0, 0, 1, 1)
    return [i.id for i in needed_items(items, area, 32622, lambda i: i.properties["pass"])]


def test_other_zone_is_dropped_when_the_target_zone_covers_the_area() -> None:
    assert kept(item("a-other", 0, 1, 32621), item("b-target", 0, 1, 32622)) == ["b-target"]


def test_other_zone_is_kept_when_it_fills_a_gap() -> None:
    items = kept(item("a-other", 0, 1, 32621), item("b-target", 0.5, 1, 32622))
    assert items == ["b-target", "a-other"]


def test_passes_are_judged_separately() -> None:
    items = kept(item("a", 0, 1, 32622, "first"), item("b", 0, 1, 32622, "second"))
    assert items == ["a", "b"]


def test_item_outside_the_area_is_dropped() -> None:
    assert kept(item("a", 5, 6, 32622)) == []


@pytest.mark.parametrize("limit", ["GDAL_HTTP_TIMEOUT", "GDAL_HTTP_LOW_SPEED_TIME"])
def test_a_silent_server_does_not_block_a_read(limit: str) -> None:
    # Each limit must end the read alone, so the other one is set far too high to help.
    options = {
        **GDAL_HTTP_OPTIONS,
        "GDAL_HTTP_TIMEOUT": "60",
        "GDAL_HTTP_LOW_SPEED_TIME": "60",
        "GDAL_HTTP_MAX_RETRY": "0",
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        limit: "1",
    }
    with socket.create_server(("127.0.0.1", 0)) as server:  # accepts, never answers
        url = f"http://127.0.0.1:{server.getsockname()[1]}/{limit}.tif"
        start = time.monotonic()
        with rasterio.Env(**options), pytest.raises(rasterio.errors.RasterioIOError):
            rasterio.open(url)
    assert time.monotonic() - start < 20


def test_thread_pool_stays_open_between_loads() -> None:
    # odc.stac wraps the pool in a with block. Ending its threads can hang on Windows.
    with _pool(2) as pool:
        pool.submit(int).result()
    assert _pool(2) is pool
    assert pool.submit(int, "7").result() == 7


def test_signed_urls_stay_out_of_the_log(caplog: pytest.LogCaptureFixture) -> None:
    url = "https://example.com/a/B02.tif"
    logging.getLogger("odc.loader._rio").error(
        "Failed to load %s:%d due to: '%s'", f"{url}?st=1&sig=abc%3D&sp=r", 1, "code: 404"
    )
    assert "sig=" not in caplog.text
    assert "abc" not in caplog.text
    assert url in caplog.text
    assert "code: 404" in caplog.text


def test_hide_signatures_leaves_other_text_alone() -> None:
    assert (
        hide_signatures("'x?sig=abc' failed, y?page=2") == "'x?<signature hidden>' failed, y?page=2"
    )
