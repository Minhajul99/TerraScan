"""Normalisation statistics and class weights from training tiles only (spec §6.4, ADR 0019).

    python -m terrascan.ml.normalise

Writes config/normalisation.json. It names the sha256 of config/split_tiles.csv, so a model
can check that its statistics belong to the frozen split.
"""

import argparse
import hashlib
import json
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from terrascan.ml.dataset import Chip, load_chip
from terrascan.pipeline.features import OPTICAL_CHANNELS, RADAR_CHANNELS

ROOT = Path(__file__).resolve().parents[2]
STATS_FILE = ROOT / "config" / "normalisation.json"


@dataclass
class ChannelStats:
    """Count, sum and sum of squares per channel over finite values, in float64."""

    channels: int
    count: NDArray[np.float64] = field(init=False)
    total: NDArray[np.float64] = field(init=False)
    squares: NDArray[np.float64] = field(init=False)

    def __post_init__(self) -> None:
        self.count, self.total, self.squares = (np.zeros(self.channels) for _ in range(3))

    def add(self, values: NDArray[np.float32]) -> None:
        """Add one (channels, y, x) array. NaN is skipped."""
        flat = values.reshape(self.channels, -1).astype(np.float64)
        ok = np.isfinite(flat)
        clean = np.where(ok, flat, 0.0)
        self.count += ok.sum(axis=1)
        self.total += clean.sum(axis=1)
        self.squares += (clean * clean).sum(axis=1)

    def merge(self, other: "ChannelStats") -> None:
        self.count += other.count
        self.total += other.total
        self.squares += other.squares

    def mean(self) -> NDArray[np.float64]:
        return np.asarray(self.total / np.maximum(self.count, 1))

    def std(self) -> NDArray[np.float64]:
        variance = self.squares / np.maximum(self.count, 1) - self.mean() ** 2
        return np.asarray(np.sqrt(np.maximum(variance, 0.0)))


def class_weights(counts: Sequence[int]) -> list[float]:
    """Median frequency balancing: weight = median frequency / class frequency.

    counts[0] is Ignore and gets weight 0. A class without pixels also gets 0.
    """
    present = np.array([c for c in counts[1:] if c > 0], dtype=np.float64)
    if present.size == 0:
        return [0.0] * len(counts)
    median = float(np.median(present))
    return [0.0] + [round(median / c, 4) if c > 0 else 0.0 for c in counts[1:]]


@dataclass
class TrainingStats:
    optical: ChannelStats = field(default_factory=lambda: ChannelStats(len(OPTICAL_CHANNELS)))
    radar: ChannelStats = field(default_factory=lambda: ChannelStats(len(RADAR_CHANNELS)))
    optical_counts: NDArray[np.int64] = field(default_factory=lambda: np.zeros(5, np.int64))
    radar_counts: NDArray[np.int64] = field(default_factory=lambda: np.zeros(3, np.int64))
    tiles: int = 0

    def add(self, chip: Chip) -> None:
        self.optical.add(chip.optical)
        self.radar.add(chip.radar)
        self.optical_counts += np.bincount(chip.label_optical.ravel(), minlength=5)
        self.radar_counts += np.bincount(chip.label_radar.ravel(), minlength=3)
        self.tiles += 1

    def merge(self, other: "TrainingStats") -> None:
        self.optical.merge(other.optical)
        self.radar.merge(other.radar)
        self.optical_counts += other.optical_counts
        self.radar_counts += other.radar_counts
        self.tiles += other.tiles


def gather(paths: Iterable[Path], workers: int = 8) -> TrainingStats:
    """Statistics over the chips, read in parallel."""

    def part(chunk: list[Path]) -> TrainingStats:
        stats = TrainingStats()
        for path in chunk:
            stats.add(load_chip(path))
        return stats

    paths = list(paths)
    chunks = [paths[i::workers] for i in range(workers)]
    result = TrainingStats()
    with ThreadPoolExecutor(workers) as pool:
        for stats in pool.map(part, chunks):
            result.merge(stats)
    return result


def as_json(stats: TrainingStats, split_sha256: str) -> dict[str, Any]:
    def channels(names: Sequence[str], values: ChannelStats) -> dict[str, Any]:
        return {
            "channels": list(names),
            "mean": [round(float(v), 6) for v in values.mean()],
            "std": [round(float(v), 6) for v in values.std()],
            "valid_pixels": [int(v) for v in values.count],
        }

    return {
        "note": "Training tiles only (ADR 0012). Written by python -m terrascan.ml.normalise.",
        "split_tiles_sha256": split_sha256,
        "tiles": stats.tiles,
        "optical": channels(OPTICAL_CHANNELS, stats.optical),
        "radar": channels(RADAR_CHANNELS, stats.radar),
        "class_pixels": {
            "optical": stats.optical_counts.tolist(),
            "radar": stats.radar_counts.tolist(),
        },
        "class_weights": {
            "optical": class_weights(stats.optical_counts.tolist()),
            "radar": class_weights(stats.radar_counts.tolist()),
        },
    }


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - needs the chips
    from terrascan.labels import chips, splits

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)
    train = [t for t in splits.read_tiles() if t.split == splits.TRAIN]
    stats = gather((chips.CHIPS_DIR / t.fire / f"{t.tile}.npz" for t in train), args.workers)
    split_sha256 = hashlib.sha256(splits.TILES_FILE.read_bytes()).hexdigest()
    STATS_FILE.write_text(
        json.dumps(as_json(stats, split_sha256), indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{stats.tiles} training tiles, class pixels {stats.optical_counts.tolist()}")


if __name__ == "__main__":  # pragma: no cover
    main()
