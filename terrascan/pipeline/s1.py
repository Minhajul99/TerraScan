"""Sentinel-1 composite and change features (spec §5.3)."""

import warnings
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from numpy.typing import NDArray

from terrascan.pipeline.indices import FloatArray

# A pass counts for the orbit choice when it covers at least this share of the pixels.
MIN_PASS_COVERAGE = 0.5


@dataclass(frozen=True)
class S1Stack:
    """Passes of one window on one pixel grid. Values are linear gamma0, NaN = no data."""

    bands: Mapping[str, FloatArray]  # "vv" and "vh", each (time, y, x)
    orbits: tuple[int, ...]  # relative orbit of each pass
    times: tuple[datetime, ...]

    def coverage(self) -> FloatArray:
        """Share of pixels with data in every band, per pass."""
        valid = np.logical_and.reduce([np.isfinite(v) for v in self.bands.values()])
        return np.asarray(valid.mean(axis=(1, 2)), dtype=np.float32)


@dataclass(frozen=True)
class S1Change:
    """Pre and post composites in dB, from matching orbits where possible."""

    pre_db: Mapping[str, FloatArray]
    post_db: Mapping[str, FloatArray]
    orbit: int | None  # None when orbits are mixed
    mixed_geometry: bool
    newest: datetime | None  # newest post pass used

    def log_ratio(self, band: str) -> FloatArray:
        """Post minus pre, in dB."""
        return np.asarray(self.post_db[band] - self.pre_db[band], dtype=np.float32)


def choose_orbit(pre: Sequence[int], post: Sequence[int]) -> int | None:
    """Relative orbit present in both windows with the most passes overall.

    Returns None when no orbit is in both windows. Ties go to the orbit with the more
    balanced windows, then to the lower orbit number, so the result is always the same.
    """
    n_pre, n_post = Counter(pre), Counter(post)
    shared = n_pre.keys() & n_post.keys()
    if not shared:
        return None
    return min(shared, key=lambda o: (-(n_pre[o] + n_post[o]), -min(n_pre[o], n_post[o]), o))


def to_db(linear: FloatArray) -> FloatArray:
    """Linear power to decibels. Zero and negative values become NaN."""
    positive = np.where(linear > 0, linear, np.nan)
    return np.asarray(10 * np.log10(positive), dtype=np.float32)


def _median_db(stack: S1Stack, use: NDArray[np.bool_]) -> dict[str, FloatArray]:
    result: dict[str, FloatArray] = {}
    for name, values in stack.bands.items():
        with warnings.catch_warnings():
            # Pixels outside every pass are expected. They stay NaN.
            warnings.simplefilter("ignore", RuntimeWarning)
            result[name] = to_db(np.nanmedian(values[use], axis=0))
    return result


def window_composite(stack: S1Stack) -> dict[str, FloatArray]:
    """Median of every pass in the stack, in dB. NaN everywhere without passes."""
    return _median_db(stack, np.ones(len(stack.orbits), dtype=np.bool_))


def change(pre: S1Stack, post: S1Stack) -> S1Change:
    """Composite both windows from one orbit, or from all passes if no orbit is shared."""

    def covering(stack: S1Stack) -> list[int]:
        full = stack.coverage() >= MIN_PASS_COVERAGE
        return [o for o, ok in zip(stack.orbits, full, strict=True) if ok]

    orbit = choose_orbit(covering(pre), covering(post))
    use_pre = np.array([orbit is None or o == orbit for o in pre.orbits], dtype=np.bool_)
    use_post = np.array([orbit is None or o == orbit for o in post.orbits], dtype=np.bool_)
    used = [t for t, ok in zip(post.times, use_post, strict=True) if ok]
    return S1Change(
        pre_db=_median_db(pre, use_pre),
        post_db=_median_db(post, use_post),
        orbit=orbit,
        mixed_geometry=orbit is None,
        newest=max(used, default=None),
    )
