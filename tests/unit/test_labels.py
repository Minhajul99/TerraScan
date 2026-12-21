"""Label rules of spec §6.3 (ADR 0011, ADR 0018) on synthetic rasters. No network."""

from datetime import UTC, date, datetime

import numpy as np
import pytest
from numpy.typing import NDArray
from odc.geo.geobox import GeoBox
from shapely.geometry import box

from terrascan.labels import severity as sev
from terrascan.pipeline.indices import HIGH, IGNORE, LOW, MODERATE, UNBURNED
from terrascan.pipeline.s2 import S2Composite, S2Stack
from terrascan.pipeline.windows import Window

NAN = np.nan
GRID = GeoBox.from_bbox((0, 0, 200, 200), crs="EPSG:32622", resolution=10)  # 20 x 20 pixels


def masks(*rows: str) -> NDArray[np.bool_]:
    return np.array([[c == "x" for c in row] for row in rows])


def test_classes_inside_the_perimeter_with_edges() -> None:
    values = np.array([[0.0999, 0.10, 0.2699, 0.27, 0.6599, 0.66, -0.5, NAN]], np.float32)
    everywhere = np.ones(values.shape, np.bool_)
    nowhere = ~everywhere
    labels = sev.optical_labels(values, everywhere, nowhere, nowhere)
    assert labels.tolist() == [[UNBURNED, LOW, LOW, MODERATE, MODERATE, HIGH, UNBURNED, IGNORE]]


def test_ring_is_unburned_only_below_the_low_edge() -> None:
    values = np.array([[0.05, 0.0999, 0.10, 0.8, NAN]], np.float32)
    ring = np.ones(values.shape, np.bool_)
    labels = sev.optical_labels(values, ~ring, ring, ~ring)
    assert labels.tolist() == [[UNBURNED, UNBURNED, IGNORE, IGNORE, IGNORE]]


def test_outside_perimeter_and_ring_is_ignored() -> None:
    values = np.array([[0.0, 0.5]], np.float32)
    nowhere = np.zeros(values.shape, np.bool_)
    assert sev.optical_labels(values, nowhere, nowhere, nowhere).tolist() == [[IGNORE, IGNORE]]


def test_rule_one_wins_inside_and_in_the_ring() -> None:
    values = np.array([[0.5, 0.5, 0.0, 0.0]], np.float32)
    inside = masks("xx..")
    ring = masks("..xx")
    ignore = masks(".x.x")
    labels = sev.optical_labels(values, inside, ring, ignore)
    assert labels.tolist() == [[MODERATE, IGNORE, UNBURNED, IGNORE]]


def test_radar_labels() -> None:
    optical = np.array([[IGNORE, UNBURNED, LOW, MODERATE, HIGH]], np.uint8)
    assert sev.radar_labels(optical).tolist() == [[0, 1, 2, 2, 2]]


def test_land_cover_ignore() -> None:
    land_cover = np.array([[0, 10, 80, 90, 95]], np.uint8)
    assert sev.land_cover_ignore(land_cover).tolist() == [[True, False, True, False, False]]


def test_smoky_pixels_have_no_label_nbr_unless_seen_often() -> None:
    bands = {
        "B08": np.full((1, 4), 3000, np.uint16),
        "B12": np.full((1, 4), 1000, np.uint16),
    }
    views = np.array([[1, 2, 3, 2]], np.uint16)
    smoky = np.array([[True, True, True, False]])
    nbr = sev.label_nbr(S2Composite(bands, views, smoky, None))
    assert np.isnan(nbr[0, :2]).all()  # smoke
    assert nbr[0, 2:] == pytest.approx([0.5, 0.5], abs=1e-5)  # bright ground, and clear


def test_box_mean_matches_a_plain_loop_and_skips_nan() -> None:
    rng = np.random.default_rng(1)
    values = rng.normal(size=(9, 11)).astype(np.float32)
    values[rng.random(values.shape) < 0.2] = NAN
    got = sev.box_mean(values, 5)
    for y in range(9):
        for x in range(11):
            window = values[max(y - 2, 0) : y + 3, max(x - 2, 0) : x + 3]
            if np.isnan(values[y, x]):
                assert np.isnan(got[y, x])
            else:
                assert got[y, x] == pytest.approx(np.nanmean(window), abs=1e-5)


def test_earlier_burn_finds_patches_not_single_pixels() -> None:
    reference = np.full((25, 25), 0.6, np.float32)
    pre = reference.copy()
    pre[2:9, 2:9] = 0.2  # a burned patch: dNBR 0.4
    pre[20, 20] = -0.5  # one noisy pixel: dNBR 1.1, but its 5 x 5 mean is 0.044
    reference[0, 24] = NAN  # no reference data
    burned = sev.earlier_burn(reference, pre, np.zeros(pre.shape, np.bool_))
    assert burned[2:9, 2:9].all()  # corners too
    assert burned[9, 2:9].all()  # a margin beyond the patch
    assert not burned[13:].any()  # the noisy pixel and everything 5 px or more away
    assert not burned[:, 13:24].any()
    assert burned[0, 24]


def test_perimeter_masks_by_pixel_centre() -> None:
    # Pixel centres are at 5, 15, ... The polygon covers centres 55 to 145 in x and y.
    inside, ring = sev.perimeter_masks(box(52, 52, 148, 148), GRID, ring_m=20)
    assert inside.sum() == 10 * 10
    assert not (inside & ring).any()
    assert ring.sum() == 14 * 14 - 10 * 10 - 4  # 2 px wide, corners rounded off
    assert not ring[0].any()


def test_empty_ring() -> None:
    inside, ring = sev.perimeter_masks(box(52, 52, 148, 148), GRID, ring_m=0)
    assert inside.sum() == 100
    assert not ring.any()


class FakeSource:
    """One clear scene per window. NBR is set per window through B12."""

    def __init__(self, nbr: dict[date, NDArray[np.float32]], land_cover: int = 10) -> None:
        self.nbr = nbr
        self.land_cover = land_cover
        self.loaded: list[date] = []

    def load_s2(self, geobox: GeoBox, start: date, end: date) -> S2Stack:
        self.loaded.append(start)
        nbr = self.nbr[start]
        b08 = np.full(nbr.shape, 3000.0)
        b12 = b08 * (1 - nbr) / (1 + nbr)  # inverse of NBR = (B08 - B12) / (B08 + B12)
        scl = np.where(np.isnan(nbr), 9, 4).astype(np.uint8)
        return S2Stack(
            {
                "B02": np.full((1, *nbr.shape), 300, np.uint16),
                "B08": b08.astype(np.uint16)[None],
                "B12": np.nan_to_num(b12).round().astype(np.uint16)[None],
            },
            scl[None],
            np.zeros(1, np.uint16),
            (datetime(start.year, start.month, start.day, tzinfo=UTC),),
        )

    def load_s1(self, geobox: GeoBox, start: date, end: date) -> object:
        raise AssertionError("labels never use radar images")

    def load_worldcover(self, geobox: GeoBox) -> NDArray[np.uint8]:
        land_cover = np.full(geobox.shape, self.land_cover, np.uint8)
        land_cover[0, 0] = 80
        return land_cover


PRE = Window(date(2023, 6, 1), date(2023, 7, 10))
POST = Window(date(2023, 8, 1), date(2023, 8, 31))
EXTENDED = Window(date(2024, 6, 15), date(2024, 9, 15))
EARLIER = Window(date(2022, 6, 15), date(2022, 9, 15))
PERIMETER = box(52, 52, 148, 148)  # pixels 5 to 14 in x and y


def nbr_map(value: float) -> NDArray[np.float32]:
    return np.full(GRID.shape, value, np.float32)


def test_build_labels_end_to_end() -> None:
    extended = nbr_map(0.5)  # dNBR 0 everywhere ...
    extended[5:15, 5:10] = -0.3  # ... High in the west half of the fire
    extended[1, 1] = NAN  # cloud in the ring
    source = FakeSource({PRE.start: nbr_map(0.5), EXTENDED.start: extended})
    labels = sev.build_labels(source, GRID, PERIMETER, PRE, POST, EXTENDED)  # type: ignore[arg-type]
    optical = labels.optical
    assert (optical[5:15, 5:10] == HIGH).all()
    assert (optical[5:15, 10:15] == UNBURNED).all()
    assert optical[0, 0] == IGNORE  # water
    assert optical[1, 1] == IGNORE  # no data
    assert optical[0, 1] == UNBURNED  # ring, unchanged
    assert labels.radar[7, 7] == sev.RADAR_BURNED
    assert labels.version == sev.LABEL_VERSION
    assert source.loaded == [PRE.start, EXTENDED.start]


def test_build_labels_ignores_an_earlier_burn() -> None:
    pre = nbr_map(0.5)
    pre[5:10, 5:15] = -0.1  # burned before the pre window ...
    extended = pre.copy()
    extended[5:10, 5:15] = 0.4  # ... and green again a year later: dNBR -0.5
    source = FakeSource({PRE.start: pre, EXTENDED.start: extended, EARLIER.start: nbr_map(0.5)})
    without = sev.build_labels(source, GRID, PERIMETER, PRE, POST, EXTENDED)  # type: ignore[arg-type]
    assert (without.optical[5:10, 5:15] == UNBURNED).all()  # the wrong label ADR 0018 fixes
    labels = sev.build_labels(source, GRID, PERIMETER, PRE, POST, EXTENDED, EARLIER)  # type: ignore[arg-type]
    assert (labels.optical[5:10, 5:15] == IGNORE).all()
    assert (labels.optical[14:15, 5:15] == UNBURNED).all()  # beyond the 2 px margin


def test_labels_never_come_from_the_post_window() -> None:
    overlapping = Window(POST.end, date(2023, 9, 30))
    source = FakeSource({})
    with pytest.raises(ValueError, match="overlaps"):
        sev.build_labels(source, GRID, PERIMETER, PRE, POST, overlapping)  # type: ignore[arg-type]


def test_kingston_is_the_only_listed_earlier_burn() -> None:
    assert set(sev.EARLIER_BURNS) == {"2025_684"}
    reference = sev.EARLIER_BURNS["2025_684"]
    assert reference.end < date(2025, 5, 1)  # before the May 2025 fire


def test_earlier_burn_ignores_change_on_water() -> None:
    reference = np.full((15, 15), 0.6, np.float32)
    pre = reference.copy()
    water = np.zeros(pre.shape, np.bool_)
    water[5:10, 5:10] = True
    pre[water] = -0.5  # a lake whose NBR changed: dNBR 1.1
    burned = sev.earlier_burn(reference, pre, water)
    assert not burned[~water].any()  # the shore is not flagged
