"""Control ring, yearly means and the recovery index (spec §8.4)."""

from datetime import date
from pathlib import Path

import numpy as np
import pytest
import shapely
from odc.geo.geobox import GeoBox
from rasterio.transform import from_origin
from shapely.geometry import box

from terrascan.api.recovery import usable_years
from terrascan.grid.region import in_nl
from terrascan.grid.tiling import TileId, tile_bounds, tiles_near
from terrascan.pipeline import s2
from terrascan.pipeline.storage import FolderStorage
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.recovery import tile as recovery
from terrascan.recovery.map import RecoveryMapSpec, YearTiles, draw_maps, greenness_class
from terrascan.recovery.series import YearClass, add_up, newest_image, recovery_index
from terrascan.recovery.tile import (
    BANDS_NEEDED,
    CONTROL,
    MARGIN_PX,
    NO_NBR,
    RecoverySpec,
    groups_of,
    process_year,
)

SIZE = 256 + 2 * MARGIN_PX
ALL, NONE = np.ones((256, 256), np.bool_), np.zeros((256, 256), np.bool_)


def burn_map(certainty: int = 90) -> np.ndarray:
    """Unburned, with a High square of 20 x 20 pixels at the middle of the tile."""
    data = np.stack([np.ones((SIZE, SIZE)), np.full((SIZE, SIZE), certainty)]).astype(np.uint8)
    middle = SIZE // 2
    data[0, middle - 10 : middle + 10, middle - 10 : middle + 10] = 4
    return data


def test_the_ring_is_500_to_2000_m_from_the_burned_area() -> None:
    groups = groups_of(burn_map(), ALL, NONE)
    assert groups[4].sum() == 400
    ring = groups[CONTROL][128]  # the row through the middle. The square ends at column 137.
    assert not ring[137 : 137 + 49].any()
    assert ring[137 + 50 : 256].all()


def test_the_ring_follows_burned_land_outside_the_tile() -> None:
    data = np.ones((2, SIZE, SIZE), np.uint8)
    data[0, :, : MARGIN_PX - 100] = 3  # 1 km west of the tile
    ring = groups_of(data, ALL, NONE)[CONTROL]
    assert ring[:, :100].all()
    assert not ring[:, 101:].any()


def test_the_ring_is_forest_without_known_fires() -> None:
    forest, fire = ALL.copy(), NONE.copy()
    forest[:100] = False
    fire[200:] = True
    ring = groups_of(burn_map(), forest, fire)[CONTROL]
    assert ring[100:200].any()
    assert not ring[:100].any()
    assert not ring[200:].any()


def test_small_specks_do_not_move_the_ring_but_are_never_in_it() -> None:
    data = burn_map()
    data[0, MARGIN_PX + 128, MARGIN_PX + 220] = 2
    ring = groups_of(data, ALL, NONE)[CONTROL]
    assert not ring[128, 220]
    assert ring[128, 219]


def test_uncertain_pixels_are_left_out() -> None:
    assert not groups_of(burn_map(certainty=49), ALL, NONE)[4].any()


class FakeSource:
    """Every pixel has the same reflectance, and the top half is cloudy."""

    def __init__(self) -> None:
        self.asked: list[tuple[date, date]] = []

    def load_worldcover(self, geobox: GeoBox) -> np.ndarray:
        return np.full(geobox.shape, 10, np.uint8)

    def load_s2(self, geobox: GeoBox, start: date, end: date) -> object:
        self.asked.append((start, end))
        return geobox.shape


def fake_composite(shape: tuple[int, int]) -> s2.S2Composite:
    values = {"B04": 1000, "B08": 3000, "B12": 1000}
    views = np.ones(shape, np.uint16)
    views[: shape[0] // 2] = 0
    return s2.S2Composite(
        {b: np.full(shape, values.get(b, 500), np.uint16) for b in s2.BANDS},
        views,
        np.zeros(shape, np.bool_),
        None,
    )


TILE = TileId.parse("32622-0132-2070")


@pytest.fixture
def spec(tmp_path: Path) -> RecoverySpec:
    """The parent's map: one tile with a High square in the middle."""
    minx, _, _, maxy = tile_bounds(TILE)
    core = burn_map()[:, MARGIN_PX:-MARGIN_PX, MARGIN_PX:-MARGIN_PX]
    grid = GeoBox((256, 256), from_origin(minx, maxy, 10, 10), "EPSG:32622")
    FolderStorage(tmp_path).write_raster("jobs/x/best.tif", core, grid, nodata=0)
    return RecoverySpec(
        str(TILE),
        2026,
        "jobs/x/best.tif",
        (),
        PIPELINE_VERSION,
        (),
        str(tmp_path),
        date(2026, 12, 1),
    )


def test_one_tile_in_one_year(spec: RecoverySpec, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recovery.Composites.__init__.__globals__["s2"], "composite", fake_composite)
    source = FakeSource()
    out = process_year(spec, source)  # type: ignore[arg-type]
    assert source.asked == [(date(2026, 6, 15), date(2026, 9, 15))]
    high = out.groups[4]
    assert (high.pixels, high.valid) == (400, 200)  # half of it is cloudy
    assert high.ndvi / high.valid == pytest.approx(0.5, abs=1e-4)
    assert high.nbr / high.valid == pytest.approx(0.5, abs=1e-4)
    assert out.groups[CONTROL].valid > 0
    assert len(out.new_composites) == 1

    # The NBR of the burned pixels, for the map. Clouds and unburned ground stay empty.
    assert out.nbr_path is not None
    assert out.stats()["nbr"] == out.nbr_path
    nbr = FolderStorage(Path(spec.storage)).read_raster(out.nbr_path)[0]
    assert (nbr != NO_NBR).sum() == 200
    assert set(nbr[nbr != NO_NBR]) == {5000}


def test_a_composite_with_some_bands_only_is_not_kept(
    spec: RecoverySpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A severity job could take it from the cache, and it needs all bands."""

    def some(shape: tuple[int, int]) -> s2.S2Composite:
        full = fake_composite(shape)
        bands = {b: full.bands[b] for b in BANDS_NEEDED}
        return s2.S2Composite(bands, full.obs_count, full.smoke_suspect, None)

    monkeypatch.setattr(recovery.Composites.__init__.__globals__["s2"], "composite", some)
    out = process_year(spec, FakeSource())  # type: ignore[arg-type]
    assert out.groups[4].valid == 200
    assert out.new_composites == ()
    assert not list(Path(spec.storage).glob("composites/**/*.tif"))


def test_greenness_is_a_share_of_the_forest_nearby() -> None:
    nbr = np.array([NO_NBR, -2000, 1799, 1801, 3599, 3601, 5401, 9000], np.int16)
    assert greenness_class(nbr, 0.6).tolist() == [0, 1, 1, 2, 2, 3, 4, 4]


def test_a_map_for_each_year_with_forest_to_compare(tmp_path: Path) -> None:
    storage = FolderStorage(tmp_path)
    names = ["32622-0132-2070", "32622-0133-2070"]
    for name, value in zip(names, (600, 6000), strict=True):
        minx, _, _, maxy = tile_bounds(TileId.parse(name))
        grid = GeoBox((256, 256), from_origin(minx, maxy, 10, 10), "EPSG:32622")
        data = np.full((1, 256, 256), value, np.int16)
        storage.write_raster(f"tiles/{name}/nbr.tif", data, grid, NO_NBR)
    tiles = tuple((name, f"tiles/{name}/nbr.tif") for name in names)
    years = (YearTiles(2026, 0.6, tiles), YearTiles(2027, 0.05, tiles), YearTiles(2028, 0.6, ()))
    paths = draw_maps(RecoveryMapSpec("x", 32622, years, str(tmp_path)))
    assert paths == {2026: "jobs/x/recovery-2026.tif"}
    drawn = storage.read_raster(paths[2026])
    assert drawn.shape == (1, 256, 512)
    assert (set(drawn[0, :, :256].flat), set(drawn[0, :, 256:].flat)) == ({1}, {4})


def test_a_tile_far_from_the_fire_loads_no_images(spec: RecoverySpec) -> None:
    far = RecoverySpec(**{**spec.__dict__, "tile_id": "32622-0135-2070"})
    source = FakeSource()
    assert process_year(far, source).groups == {}  # type: ignore[arg-type]
    assert source.asked == []


def test_tiles_are_added_up_before_the_mean() -> None:
    sums = [
        (
            2026,
            {
                "newest": "2026-09-01",
                "groups": {"0": [500, 400, 320.0, 240.0], "4": [100, 10, 1, 2]},
            },
        ),
        (2026, {"newest": None, "groups": {"4": [100, 90, 27, 18], "2": [10, 0, 0, 0]}}),
        (
            2027,
            {"newest": "2027-08-01", "groups": {"4": [200, 200, 100, 80], "0": [99, 99, 50, 50]}},
        ),
    ]
    assert add_up(sums) == [
        YearClass(2026, 2, None, None, 0.6, 0.0),
        YearClass(2026, 4, 0.28, 0.2, 0.6, 0.5),
        YearClass(2027, 4, 0.5, 0.4, None, 1.0),  # under 1 ha of control forest
    ]
    assert newest_image(sums) == date(2027, 8, 1)


def test_recovery_index() -> None:
    assert recovery_index(0.3, 0.6) == pytest.approx(0.5)
    assert recovery_index(None, 0.6) is None
    assert recovery_index(0.3, None) is None
    assert recovery_index(0.3, 0.05) is None


def test_only_summers_that_are_over() -> None:
    fire = date(2023, 8, 3)
    assert usable_years(fire, date(2026, 9, 15)) == [2024, 2025]
    assert usable_years(fire, date(2026, 9, 16)) == [2024, 2025, 2026]
    assert usable_years(fire, date(2024, 1, 1)) == []


def test_tiles_near_an_area() -> None:
    minx, miny, maxx, maxy = tile_bounds(TILE)
    middle = box(minx + 1200, miny + 1200, maxx - 1200, maxy - 1200)
    from pyproj import Transformer

    back = Transformer.from_crs(32622, 4326, always_xy=True)
    lonlat = shapely.transform(middle, lambda xy: np.column_stack(back.transform(*xy.T)))
    assert tiles_near(lonlat, 32622, 100) == [TILE]
    assert len(tiles_near(lonlat, 32622, 2000)) == 9


@pytest.mark.parametrize(
    ("area", "inside"),
    [
        (box(-53.20, 47.82, -53.08, 47.92), True),  # Kingston, with some sea
        (box(-60.0, 53.0, -59.9, 53.1), True),  # Labrador
        (box(-63.6, 44.6, -63.5, 44.7), False),  # Halifax
        (box(-70.0, 50.0, -69.9, 50.1), False),  # Quebec
    ],
)
def test_in_nl(area: shapely.Polygon, inside: bool) -> None:
    assert in_nl(area) is inside
