"""Sentinel-2 composite rules (spec §5.2)."""

from datetime import UTC, datetime

import numpy as np
import pytest

from terrascan.pipeline.s2 import (
    BANDS,
    SCL_DROP,
    S2Stack,
    baseline_offset,
    clear_mask,
    composite,
    smoke_mask,
)

VEGETATION = 4


def stack(
    values: list[list[int]], scl: list[list[int]] | None = None, offsets: list[int] | None = None
) -> S2Stack:
    """One row of pixels per scene. Every band gets the same values."""
    dn = np.array(values, dtype=np.uint16)[:, None, :]
    classes = np.full(dn.shape, VEGETATION) if scl is None else np.array(scl)[:, None, :]
    return S2Stack(
        bands=dict.fromkeys(BANDS, dn),
        scl=classes.astype(np.uint8),
        offsets=np.array(offsets or [1000] * len(values), dtype=np.uint16),
        times=tuple(datetime(2025, 8, 1 + n, tzinfo=UTC) for n in range(len(values))),
    )


@pytest.mark.parametrize(
    ("baseline", "offset"), [("03.01", 0), ("04.00", 1000), ("05.11", 1000), ("10.00", 1000)]
)
def test_offset_starts_at_baseline_4(baseline: str, offset: int) -> None:
    assert baseline_offset(baseline) == offset


def test_median_after_harmonising() -> None:
    result = composite(stack([[1100], [1300], [1900]]))
    assert result.bands["B08"].tolist() == [[300]]
    assert result.obs_count.tolist() == [[3]]


def test_each_scene_uses_its_own_offset() -> None:
    result = composite(stack([[1500], [500]], offsets=[1000, 0]))
    assert result.bands["B08"].tolist() == [[500]]


def test_clip_at_zero_keeps_the_observation() -> None:
    result = composite(stack([[900]]))
    assert result.bands["B02"].tolist() == [[0]]
    assert result.obs_count.tolist() == [[1]]
    assert result.reflectance("B02").tolist() == [[0.0]]


@pytest.mark.parametrize("scl_class", range(12))
def test_scl_classes_dropped(scl_class: int) -> None:
    kept = clear_mask(stack([[1500]], scl=[[scl_class]]))[0, 0, 0]
    assert kept == (scl_class not in SCL_DROP)


def test_spec_scl_list() -> None:
    assert SCL_DROP == (0, 1, 3, 8, 9, 10)


def test_cloudy_pixel_does_not_affect_the_median() -> None:
    result = composite(stack([[1200], [9000], [1400]], scl=[[4], [9], [4]]))
    assert result.bands["B04"].tolist() == [[300]]
    assert result.obs_count.tolist() == [[2]]


def test_pixel_missing_in_one_band_is_not_clear() -> None:
    scenes = stack([[1500, 1500]])
    gap = scenes.bands["B12"].copy()
    gap[0, 0, 0] = 0
    scenes = S2Stack({**scenes.bands, "B12": gap}, scenes.scl, scenes.offsets, scenes.times)
    assert composite(scenes).obs_count.tolist() == [[0, 1]]


def test_no_clear_view_is_nodata() -> None:
    result = composite(stack([[1500]], scl=[[9]]))
    assert result.bands["B08"].tolist() == [[0]]
    assert np.isnan(result.reflectance("B08")).all()
    assert result.newest is None


def test_window_without_scenes() -> None:
    empty = np.zeros((0, 2, 2), np.uint16)
    scenes = S2Stack(
        dict.fromkeys(BANDS, empty), empty.astype(np.uint8), np.zeros(0, np.uint16), ()
    )
    result = composite(scenes)
    assert result.obs_count.tolist() == [[0, 0], [0, 0]]
    assert result.newest is None


def test_newest_ignores_fully_cloudy_scenes() -> None:
    result = composite(stack([[1500], [1500]], scl=[[4], [9]]))
    assert result.newest == datetime(2025, 8, 1, tzinfo=UTC)


def test_smoke_limit_is_010_after_harmonising() -> None:
    scenes = stack([[2000, 2001], [1000, 1001]], offsets=[1000, 0])
    assert smoke_mask(scenes)[:, 0].tolist() == [[False, True], [False, True]]


def test_smoky_view_is_left_out_when_a_clean_one_exists() -> None:
    result = composite(stack([[1400], [2600], [1600]]))
    assert result.bands["B08"].tolist() == [[500]]
    assert result.obs_count.tolist() == [[2]]
    assert not result.smoke_suspect.any()


def test_pixel_with_only_smoky_views_is_kept_and_marked() -> None:
    result = composite(stack([[2600, 1400], [3000, 2600]]))
    assert result.bands["B08"].tolist() == [[1800, 400]]
    assert result.smoke_suspect.tolist() == [[True, False]]


def test_cloud_is_not_smoke_suspect() -> None:
    result = composite(stack([[9000]], scl=[[9]]))
    assert not result.smoke_suspect.any()
