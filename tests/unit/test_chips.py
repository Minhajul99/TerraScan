"""Chip exporter rules (ADR 0019). No network."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import box

from terrascan.grid.tiling import TileId, tile_bounds
from terrascan.labels import chips
from terrascan.labels.severity import FireLabels
from terrascan.pipeline.s1 import S1Change
from terrascan.pipeline.s2 import BANDS, S2Composite
from terrascan.pipeline.windows import Window


def test_pre_window_follows_the_selection() -> None:
    start, end = date(2023, 7, 10), date(2023, 7, 30)
    normal = chips.pre_window(start, end, pre_previous_year=False)
    assert normal == Window(date(2023, 5, 26), date(2023, 7, 9))
    fallback = chips.pre_window(start, end, pre_previous_year=True)
    assert fallback == Window(date(2022, 5, 26), date(2022, 7, 9))
    # A pre window already moved for the season is not moved again.
    spring = chips.pre_window(date(2023, 6, 3), date(2023, 6, 20), pre_previous_year=True)
    assert spring.start.year == 2022


def test_fire_tiles_cover_the_ring() -> None:
    perimeter = box(-63.0, 50.0, -62.99, 50.01)  # about 0.7 x 1.1 km, UTM zone 20
    epsg, utm, tiles = chips.fire_tiles(perimeter)
    assert epsg == 32620
    ring = utm.buffer(2000)
    for tile in tiles:
        assert box(*tile_bounds(tile)).intersects(ring)
    assert 4 <= len(tiles) <= 9


def test_tile_order_is_random_but_fixed() -> None:
    tiles = [TileId(32620, c, r) for c in range(5) for r in range(5)]
    order = chips.tile_order("2020_1", tiles)
    assert order == chips.tile_order("2020_1", list(reversed(tiles)))
    assert order != sorted(order)
    assert order != chips.tile_order("2020_2", tiles)


def labels(labelled: int) -> FireLabels:
    optical = np.zeros(chips.TILE_PIXELS, np.uint8)
    optical[:labelled] = 3
    optical = optical.reshape(256, 256)
    return FireLabels(optical, optical.clip(0, 2))


@pytest.mark.parametrize(
    ("labelled", "in_nl", "kept"),
    [(0, True, False), (1, True, True), (3276, False, False), (3277, False, True)],
)
def test_keeps(labelled: int, in_nl: bool, kept: bool) -> None:
    assert chips.keeps(labels(labelled), in_nl) is kept


def test_chip_arrays() -> None:
    shape = (2, 2)
    view = S2Composite(
        {b: np.full(shape, 900 + n, np.uint16) for n, b in enumerate(BANDS)},
        np.array([[0, 3], [300, 1]], np.uint16),
        np.zeros(shape, np.bool_),
        None,
    )
    radar = S1Change(
        {"vv": np.full(shape, -10, np.float32), "vh": np.full(shape, -16, np.float32)},
        {"vv": np.full(shape, -11, np.float32), "vh": np.full(shape, np.nan, np.float32)},
        orbit=None,
        mixed_geometry=True,
        newest=datetime(2023, 8, 1, tzinfo=UTC),
    )
    small = FireLabels(np.ones(shape, np.uint8), np.ones(shape, np.uint8))
    arrays = chips.chip_arrays(view, view, radar, small)
    assert arrays["s2_pre"].shape == (10, 2, 2)
    assert arrays["s2_pre"][BANDS.index("B08"), 0, 0] == 900 + BANDS.index("B08")
    assert arrays["s2_pre_views"].tolist() == [[0, 3], [255, 1]]  # capped at 255
    assert arrays["s1_post_db"].dtype == np.float16
    assert arrays["s1_post_db"][0, 0, 0] == -11
    assert np.isnan(arrays["s1_post_db"][1]).all()


def write_summary(folder: Path, tile: str, status: str) -> None:
    (folder / f"{tile}.json").write_text(json.dumps({"tile": tile, "status": status}))


def test_chosen_tiles_obey_the_cap(tmp_path: Path) -> None:
    tiles = [f"32620-{c:04d}-0001" for c in range(chips.MAX_TILES_PER_FIRE + 5)]
    for n, tile in enumerate(tiles):
        write_summary(tmp_path, tile, "few_labels" if n == 0 else "kept")
    chosen = chips.chosen_tiles(tmp_path, "2020_1", in_nl=False)
    assert len(chosen) == chips.MAX_TILES_PER_FIRE
    assert tiles[0] not in chosen
    expected = [t for t in chips.tile_order("2020_1", [TileId.parse(t) for t in tiles[1:]])]
    assert chosen == expected[: chips.MAX_TILES_PER_FIRE]
    assert len(chips.chosen_tiles(tmp_path, "2020_1", in_nl=True)) == len(tiles) - 1


def test_no_summaries_yet(tmp_path: Path) -> None:
    assert chips.read_summaries(tmp_path / "missing") == {}
    assert chips.chosen_tiles(tmp_path / "missing", "2020_1", in_nl=False) == []
