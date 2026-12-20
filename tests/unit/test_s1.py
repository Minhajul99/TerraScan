"""Sentinel-1 composite rules (spec §5.3)."""

from datetime import UTC, datetime

import numpy as np
import pytest

from terrascan.pipeline.s1 import S1Stack, change, choose_orbit, to_db


def stack(values: list[float], orbits: list[int], month: int = 7) -> S1Stack:
    """One 1 x 2 pass per value. VH is a tenth of VV."""
    vv = np.array([[[v, v]] for v in values], dtype=np.float32).reshape(-1, 1, 2)
    times = tuple(datetime(2025, month, 1 + n, tzinfo=UTC) for n in range(len(values)))
    return S1Stack({"vv": vv, "vh": vv / 10}, tuple(orbits), times)


@pytest.mark.parametrize(
    ("pre", "post", "expected"),
    [
        ([105, 105, 3], [105, 3], 105),  # most passes overall
        ([7, 7, 7, 7], [105], None),  # no shared orbit
        ([7, 7, 7, 105], [105], 105),  # 7 has more passes, but only before the fire
        ([3, 3, 3, 9, 9], [3, 9, 9], 9),  # tie on 4 passes: the balanced one wins
        ([9, 3], [3, 9], 3),  # full tie: lower orbit
        ([], [105], None),
    ],
)
def test_choose_orbit(pre: list[int], post: list[int], expected: int | None) -> None:
    assert choose_orbit(pre, post) == expected


def test_to_db() -> None:
    db = to_db(np.array([1.0, 0.1, 0.0, -1.0, np.nan], dtype=np.float32))
    assert db[:2].tolist() == pytest.approx([0.0, -10.0])
    assert np.isnan(db[2:]).all()


def test_change_uses_one_orbit_and_linear_median() -> None:
    pre = stack([0.1, 0.1, 0.2, 5.0], [105, 105, 105, 3])
    post = stack([0.01, 5.0], [105, 54], month=8)
    result = change(pre, post)
    assert result.orbit == 105
    assert not result.mixed_geometry
    assert result.pre_db["vv"][0, 0] == pytest.approx(-10.0)
    assert result.log_ratio("vv")[0, 0] == pytest.approx(-10.0, abs=1e-4)
    assert result.log_ratio("vh")[0, 0] == pytest.approx(-10.0, abs=1e-4)
    assert result.newest == datetime(2025, 8, 1, tzinfo=UTC)


def test_no_shared_orbit_is_mixed_geometry() -> None:
    result = change(stack([0.1], [3]), stack([0.1], [105], month=8))
    assert result.mixed_geometry
    assert result.orbit is None
    assert result.log_ratio("vv")[0, 0] == pytest.approx(0.0)


def test_orbit_that_misses_the_area_is_not_chosen() -> None:
    pre = stack([0.1, 0.1, 0.1], [3, 3, 105])
    post = stack([0.1, 0.1], [3, 105], month=8)
    pre.bands["vv"][:2] = np.nan
    assert change(pre, post).orbit == 105


def test_no_passes_gives_nodata() -> None:
    empty = np.zeros((0, 1, 2), np.float32)
    result = change(stack([0.1], [105]), S1Stack({"vv": empty, "vh": empty}, (), ()))
    assert result.mixed_geometry
    assert np.isnan(result.log_ratio("vv")).all()
    assert result.newest is None
