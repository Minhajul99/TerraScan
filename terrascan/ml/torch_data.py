"""PyTorch datasets with paired pre/post augmentation (spec §7.3, T-4.1, ADR 0021).

Chips hold pre and post stacked in one array, so a flip or rotation always moves both
together. Brightness jitter scales every reflectance band of pre and post by the same
factor, which leaves NDVI, NBR and dNBR as they were.
"""

import hashlib
from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import torch
from numpy.typing import NDArray
from torch.utils.data import Dataset, Sampler

from terrascan.ml.dataset import Chip, load_chip
from terrascan.ml.normaliser import Kind, Normaliser
from terrascan.pipeline.indices import IGNORE

REFLECTANCE_CHANNELS = 20  # the 10 pre and 10 post bands come first in OPTICAL_CHANNELS
RADAR_DB_CHANNELS = 4  # VV and VH, pre and post, before the two ratios
JITTER = 0.05  # reflectance x (1 +- 5%), radar +- 0.5 dB
RADAR_JITTER_DB = 0.5


def inputs_and_labels(chip: Chip, kind: Kind) -> tuple[NDArray[np.float32], NDArray[np.uint8]]:
    """Model channels and labels. A pixel missing any input channel becomes Ignore."""
    values = chip.optical if kind == "optical" else chip.radar
    labels = (chip.label_optical if kind == "optical" else chip.label_radar).copy()
    labels[~np.isfinite(values).all(axis=0)] = IGNORE
    return values, labels


def augment(
    values: NDArray[np.float32], labels: NDArray[np.uint8], kind: Kind, rng: np.random.Generator
) -> tuple[NDArray[np.float32], NDArray[np.uint8]]:
    """Random flip, 90-degree rotation and brightness jitter, the same for pre and post."""
    turns = int(rng.integers(4))
    values, labels = np.rot90(values, turns, axes=(1, 2)), np.rot90(labels, turns)
    if rng.random() < 0.5:
        values, labels = values[:, :, ::-1], labels[:, ::-1]
    values = values.copy()
    if kind == "optical":
        values[:REFLECTANCE_CHANNELS] *= np.float32(1 + rng.uniform(-JITTER, JITTER))
    else:
        values[:RADAR_DB_CHANNELS] += np.float32(rng.uniform(-RADAR_JITTER_DB, RADAR_JITTER_DB))
    return values, np.ascontiguousarray(labels)


class ChipDataset(Dataset[tuple[torch.Tensor, torch.Tensor]]):
    """(inputs, labels) per chip: float32 (channels, 256, 256) and int64 (256, 256)."""

    def __init__(
        self,
        paths: Sequence[Path],
        kind: Kind,
        normaliser: Normaliser,
        augmented: bool = False,
        seed: int = 0,
    ) -> None:
        self.paths = list(paths)
        self.kind: Kind = kind
        self.normaliser = normaliser
        self.augmented = augmented
        self.seed = seed

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, key: int) -> tuple[torch.Tensor, torch.Tensor]:
        # The key is epoch * len(self) + index (see EpochSampler), so each epoch augments
        # differently. A plain index is epoch 0.
        epoch, index = divmod(key, len(self.paths))
        values, labels = inputs_and_labels(load_chip(self.paths[index]), self.kind)
        if self.augmented:
            key_text = f"{self.seed}|{epoch}|{index}".encode()
            rng = np.random.default_rng(int(hashlib.sha256(key_text).hexdigest()[:8], 16))
            values, labels = augment(values, labels, self.kind, rng)
        return (
            torch.from_numpy(self.normaliser.apply(values)),
            torch.from_numpy(labels.astype(np.int64)),
        )


class EpochSampler(Sampler[int]):
    """Shuffles the chips each epoch and passes the epoch to the dataset inside each key.

    DataLoader workers keep their own copy of the dataset for the whole run, so setting an
    attribute on the dataset in the training loop never reaches them. The sampler runs in the
    main process, and each key it yields is epoch * size + index.
    """

    def __init__(self, size: int, seed: int) -> None:
        self.size = size
        self.seed = seed
        self.epoch = 0

    def set_epoch(self, epoch: int) -> None:
        self.epoch = epoch

    def __len__(self) -> int:
        return self.size

    def __iter__(self) -> Iterator[int]:
        order = np.random.default_rng([self.seed, self.epoch]).permutation(self.size)
        return iter((self.epoch * self.size + order).tolist())
