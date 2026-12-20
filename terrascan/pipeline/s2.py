"""Sentinel-2 composite (spec §5.2)."""

import warnings
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from numpy.typing import NDArray

from terrascan.pipeline.indices import FloatArray, nbr

BANDS = ("B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B11", "B12")
SCALE = 1e-4

# SCL classes to drop: no data, saturated, cloud shadow, cloud (medium, high), cirrus.
SCL_DROP = (0, 1, 3, 8, 9, 10)

# Blue reflectance above which an SCL-clear pixel counts as smoke (ADR 0015). Smoke is bright
# in blue and almost invisible in SWIR, so NBR does not help to find it.
SMOKE_B02_MIN = 0.10


@dataclass(frozen=True)
class S2Stack:
    """Scenes of one window on one pixel grid, as delivered (not harmonised)."""

    bands: Mapping[str, NDArray[np.uint16]]  # each (time, y, x), 0 = no data
    scl: NDArray[np.uint8]  # (time, y, x)
    offsets: NDArray[np.uint16]  # (time,), see baseline_offset
    times: tuple[datetime, ...]


@dataclass(frozen=True)
class S2Composite:
    """Median composite.

    A pixel has data where obs_count > 0. The value 0 is not proof of missing data,
    because a very dark pixel can be 0 after harmonisation.
    """

    bands: Mapping[str, NDArray[np.uint16]]  # each (y, x), reflectance / SCALE
    obs_count: NDArray[np.uint16]  # (y, x), views used in the median
    smoke_suspect: NDArray[np.bool_]  # (y, x), every clear view looked like smoke
    newest: datetime | None  # newest scene with at least one clear pixel

    def reflectance(self, band: str) -> FloatArray:
        """Reflectance of one band, NaN where there is no data."""
        values = self.bands[band].astype(np.float32) * np.float32(SCALE)
        values[self.obs_count == 0] = np.nan
        return values

    def nbr(self) -> FloatArray:
        return nbr(self.reflectance("B08"), self.reflectance("B12"))


def baseline_offset(processing_baseline: str) -> int:
    """Value to subtract from the pixel values: 1000 from baseline 04.00 on."""
    major = int(processing_baseline.split(".")[0])
    return 1000 if major >= 4 else 0


def clear_mask(stack: S2Stack) -> NDArray[np.bool_]:
    """True where a pixel is clear in the SCL and has data in every band."""
    clear: NDArray[np.bool_] = ~np.isin(stack.scl, SCL_DROP)
    for values in stack.bands.values():
        clear &= values > 0
    return clear


def smoke_mask(stack: S2Stack) -> NDArray[np.bool_]:
    """True where a view is too bright in blue, so it is probably smoke or missed haze."""
    limits = stack.offsets.astype(np.float32) + SMOKE_B02_MIN / SCALE
    return np.asarray(stack.bands["B02"] > limits[:, None, None], dtype=np.bool_)


def composite(stack: S2Stack) -> S2Composite:
    """Harmonise, drop cloudy and smoky views and take the median per band.

    Where every clear view is smoky, the smoky views are used and the pixel is marked
    smoke_suspect, so the caller can fall back to radar.
    """
    clear = clear_mask(stack)
    smoke_free = clear & ~smoke_mask(stack)
    smoke_suspect = np.asarray(clear.any(axis=0) & ~smoke_free.any(axis=0), dtype=np.bool_)
    clear = smoke_free | (clear & smoke_suspect)
    obs_count = clear.sum(axis=0).astype(np.uint16)
    offsets = stack.offsets.astype(np.float32)[:, None, None]
    bands: dict[str, NDArray[np.uint16]] = {}
    for name, values in stack.bands.items():
        corrected = np.clip(values.astype(np.float32) - offsets, 0, None)
        corrected[~clear] = np.nan
        with warnings.catch_warnings():
            # Pixels with no clear view are expected. They become 0.
            warnings.simplefilter("ignore", RuntimeWarning)
            median = np.nanmedian(corrected, axis=0)
        bands[name] = np.nan_to_num(median).round().astype(np.uint16)
    used = [t for t, seen in zip(stack.times, clear.any(axis=(1, 2)), strict=True) if seen]
    return S2Composite(bands, obs_count, smoke_suspect, max(used, default=None))
