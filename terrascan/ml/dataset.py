"""Reading training chips (ADR 0019). No torch here, so the statistics and tests stay light."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from terrascan.pipeline.features import optical_features, radar_features
from terrascan.pipeline.indices import FloatArray
from terrascan.pipeline.s2 import SCALE


@dataclass(frozen=True)
class Chip:
    """Model channels and labels of one tile. NaN in a channel means no data."""

    optical: FloatArray  # (25, y, x), features.OPTICAL_CHANNELS
    radar: FloatArray  # (6, y, x), features.RADAR_CHANNELS
    label_optical: NDArray[np.uint8]  # (y, x), 0 ignore, 1 to 4 severity
    label_radar: NDArray[np.uint8]  # (y, x), 0 ignore, 1 unburned, 2 burned
    post_smoke: NDArray[np.bool_]  # (y, x), the post optical view is smoke_suspect


def reflectance(stored: NDArray[np.uint16], views: NDArray[np.uint8]) -> FloatArray:
    """Stored composite bands (band, y, x) to reflectance, NaN where there was no view."""
    values = stored.astype(np.float32) * np.float32(SCALE)
    values[:, views == 0] = np.nan
    return values


def load_chip(path: Path) -> Chip:
    """Read one .npz written by terrascan.labels.chips. Never unpickles anything."""
    with np.load(path, allow_pickle=False) as data:
        return Chip(
            optical=optical_features(
                reflectance(data["s2_pre"], data["s2_pre_views"]),
                reflectance(data["s2_post"], data["s2_post_views"]),
            ),
            radar=radar_features(
                data["s1_pre_db"].astype(np.float32), data["s1_post_db"].astype(np.float32)
            ),
            label_optical=data["label_optical"],
            label_radar=data["label_radar"],
            post_smoke=data["s2_post_smoke"],
        )
