"""Golden files: a 32 x 32 px patch on the edge of the 2025 Kingston burn.

If one fails, the pipeline output changed. See README.md in this folder.
"""

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from terrascan.pipeline import s1, s2
from terrascan.pipeline.indices import dnbr, severity_class

HERE = Path(__file__).parent
WINDOWS = ("pre", "post")


def _times(values: np.ndarray) -> tuple[datetime, ...]:
    return tuple(datetime.fromisoformat(str(v)) for v in values)


def _composite(data: np.lib.npyio.NpzFile, window: str) -> s2.S2Composite:
    return s2.composite(
        s2.S2Stack(
            dict(zip(s2.BANDS, data[f"{window}_dn"], strict=True)),
            data[f"{window}_scl"],
            data[f"{window}_offsets"],
            _times(data[f"{window}_times"]),
        )
    )


@pytest.mark.parametrize("window", WINDOWS)
def test_s2_composite(window: str) -> None:
    with np.load(HERE / "kingston_s2.npz", allow_pickle=False) as data:
        result = _composite(data, window)
        actual = np.stack([result.bands[b] for b in s2.BANDS])
        np.testing.assert_array_equal(actual, data[f"{window}_expected"])
        np.testing.assert_array_equal(result.obs_count, data[f"{window}_expected_count"])
        np.testing.assert_array_equal(result.smoke_suspect, data[f"{window}_expected_smoke"])


def test_patch_holds_burned_and_unburned_ground() -> None:
    with np.load(HERE / "kingston_s2.npz", allow_pickle=False) as data:
        change = dnbr(_composite(data, "pre").nbr(), _composite(data, "post").nbr())
    assert {1, 4} <= set(np.unique(severity_class(change)).tolist())


def test_s1_log_ratio() -> None:
    with np.load(HERE / "kingston_s1.npz", allow_pickle=False) as data:
        stacks = [
            s1.S1Stack(
                dict(zip(("vv", "vh"), data[f"{w}_linear"], strict=True)),
                tuple(int(o) for o in data[f"{w}_orbits"]),
                _times(data[f"{w}_times"]),
            )
            for w in WINDOWS
        ]
        result = s1.change(*stacks)
        actual = np.stack([result.log_ratio(b) for b in ("vv", "vh")])
        # Logarithms can differ in the last digit between platforms.
        np.testing.assert_allclose(actual, data["expected_ratio"], atol=1e-4)
    assert result.orbit == 105
    assert not result.mixed_geometry
