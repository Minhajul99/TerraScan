"""PyTorch datasets and augmentation (T-4.1). Skipped without torch (CI)."""

import json
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from terrascan.ml import torch_data as td  # noqa: E402
from terrascan.ml.dataset import Chip  # noqa: E402
from terrascan.pipeline.features import (  # noqa: E402
    OPTICAL_CHANNELS,
    RADAR_CHANNELS,
    optical_features,
    radar_features,
)

NAN = np.nan


def stats_file(tmp_path: Path, channels: tuple[str, ...] = OPTICAL_CHANNELS) -> Path:
    path = tmp_path / "n.json"
    block = {
        "channels": list(channels),
        "mean": [0.1] * len(channels),
        "std": [0.5] * len(channels),
    }
    radar = {"channels": list(RADAR_CHANNELS), "mean": [0.0] * 6, "std": [1.0] * 6}
    path.write_text(json.dumps({"optical": block, "radar": radar}))
    return path


def test_normaliser(tmp_path: Path) -> None:
    norm = td.Normaliser.from_file(stats_file(tmp_path), "optical")
    values = np.full((25, 1, 2), 0.6, np.float32)
    values[3, 0, 1] = NAN
    out = norm.apply(values)
    assert out[0, 0, 0] == pytest.approx(1.0)
    assert out[3, 0, 1] == 0.0
    with pytest.raises(ValueError, match="channels"):
        td.Normaliser.from_file(stats_file(tmp_path, ("a",) * 25), "optical")


def random_chip(rng: np.random.Generator, size: int = 8) -> Chip:
    pre = rng.uniform(0.02, 0.4, (10, size, size)).astype(np.float32)
    post = rng.uniform(0.02, 0.4, (10, size, size)).astype(np.float32)
    pre_db = rng.uniform(-20, -5, (2, size, size)).astype(np.float32)
    post_db = rng.uniform(-20, -5, (2, size, size)).astype(np.float32)
    label = rng.integers(0, 5, (size, size)).astype(np.uint8)
    return Chip(
        optical_features(pre, post),
        radar_features(pre_db, post_db),
        label,
        np.minimum(label, 2),
        np.zeros((size, size), np.bool_),
    )


def test_missing_inputs_become_ignore() -> None:
    chip = random_chip(np.random.default_rng(0))
    chip.optical[12, 2, 3] = NAN
    chip.label_optical[2, 3] = 4
    _, labels = td.inputs_and_labels(chip, "optical")
    assert labels[2, 3] == 0
    assert chip.label_optical[2, 3] == 4  # the chip itself is not changed


@pytest.mark.parametrize("kind", ["optical", "radar"])
def test_augment_moves_inputs_and_labels_together(kind: td.Kind) -> None:
    rng = np.random.default_rng(1)
    chip = random_chip(rng)
    values, labels = td.inputs_and_labels(chip, kind)
    values = values.copy()
    values[-1] = labels  # a channel that is a copy of the labels must stay one
    for seed in range(8):
        moved, moved_labels = td.augment(values, labels, kind, np.random.default_rng(seed))
        assert (moved[-1] == moved_labels).all()
        assert moved.shape == values.shape


def test_jitter_keeps_indices_and_ratios() -> None:
    chip = random_chip(np.random.default_rng(2))
    rng = np.random.default_rng(5)
    values, _ = td.inputs_and_labels(chip, "optical")
    moved, _ = td.augment(values, chip.label_optical, "optical", rng)
    # Undo the geometry with the same draw, then compare the indices.
    rng = np.random.default_rng(5)
    turns = int(rng.integers(4))
    flip = rng.random() < 0.5
    back = moved[:, :, ::-1] if flip else moved
    back = np.rot90(back, -turns, axes=(1, 2))
    ratio = back[0] / values[0]
    assert np.allclose(ratio, ratio[0, 0], rtol=1e-5)  # one factor for every band, pre and post
    assert np.allclose(back[19] / values[19], ratio[0, 0], rtol=1e-5)
    indices = optical_features(back[:10], back[10:20])[20:]
    assert np.allclose(indices, values[20:], atol=1e-4)


def test_dataset_items(tmp_path: Path) -> None:
    from tests.unit.test_dataset import write_chip

    paths = []
    for n in range(2):
        write_chip(tmp_path / f"{n}.npz")
        paths.append(tmp_path / f"{n}.npz")
    norm = td.Normaliser.from_file(stats_file(tmp_path), "optical")
    data = td.ChipDataset(paths, "optical", norm, augmented=True, seed=3)
    inputs, labels = data[0]
    assert inputs.dtype == torch.float32 and inputs.shape == (25, 4, 4)
    assert labels.dtype == torch.int64 and labels.shape == (4, 4)
    assert torch.equal(data[0][0], inputs)  # same epoch, same augmentation
    assert len(data) == 2
    sampler = td.EpochSampler(len(data), seed=3)
    epoch_zero = list(sampler)
    sampler.set_epoch(1)
    epoch_one = list(sampler)
    assert sorted(epoch_zero) == [0, 1] and sorted(epoch_one) == [2, 3]
    assert epoch_one == list(sampler)  # the same epoch always gives the same order
    changed = [not torch.equal(data[n + 2][0], data[n][0]) for n in range(2)]
    assert any(changed)  # a later epoch augments the same chip differently
