"""Normalised model inputs, for training and for the worker. No torch here."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from terrascan.pipeline.features import OPTICAL_CHANNELS, RADAR_CHANNELS

Kind = Literal["optical", "radar"]


@dataclass(frozen=True)
class Normaliser:
    """Per-channel mean and standard deviation from config/normalisation.json."""

    mean: NDArray[np.float32]
    std: NDArray[np.float32]

    @classmethod
    def from_file(cls, path: Path, kind: Kind) -> "Normaliser":
        stats = json.loads(path.read_text(encoding="utf-8"))[kind]
        expected = OPTICAL_CHANNELS if kind == "optical" else RADAR_CHANNELS
        if tuple(stats["channels"]) != expected:
            raise ValueError(f"{path} has other {kind} channels than the code")
        return cls(
            np.asarray(stats["mean"], np.float32),
            np.maximum(np.asarray(stats["std"], np.float32), 1e-6),
        )

    def apply(self, values: NDArray[np.float32]) -> NDArray[np.float32]:
        """Normalise (channels, y, x). NaN becomes 0, the mean."""
        scaled = (values - self.mean[:, None, None]) / self.std[:, None, None]
        return np.asarray(np.nan_to_num(scaled, nan=0.0, posinf=0.0, neginf=0.0), np.float32)
