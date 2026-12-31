"""Trial runs of the optical U-Net for T-9.10, used by t-9.10-optical-trials.ipynb.

    python notebooks/t910_trials.py NAME --crop 512 --weight-power 0.5 --epochs 30

A spike: nothing in terrascan/ may import it. It trains on the training fires and scores on the
validation fires. It never reads a test fire, so a choice made here does not touch the test set.

Each trial writes NAME.json (settings and the score of every epoch) and NAME.pt (the best
weights) to data/interim/t910/, which git ignores. Nothing goes to MLflow or data/models. A
model that wins here is trained again with terrascan.ml.train before it is used.

crop           size of a training crop in pixels. 256 is one tile, 512 also shows its neighbours.
weight_power   exponent on the class weights: 1 = as in the live model, 0.5 = milder, 0 = none.
"""

import argparse
import json
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from terrascan.labels import chips, splits  # noqa: E402
from terrascan.ml.dataset import load_chip  # noqa: E402
from terrascan.ml.metrics import Confusion  # noqa: E402
from terrascan.ml.models import build_model, load_weights  # noqa: E402
from terrascan.ml.normaliser import Normaliser  # noqa: E402
from terrascan.ml.torch_data import augment  # noqa: E402

OUT = ROOT / "data" / "interim" / "t910"
STATS = json.loads((ROOT / "config" / "normalisation.json").read_text(encoding="utf-8"))
CLASS_WEIGHTS = STATS["class_weights"]["optical"]  # index 0 is Ignore
NORM = Normaliser.from_file(ROOT / "config" / "normalisation.json", "optical")
TILE = 256
INPUT = 320  # what the live model gets: the tile and 32 pixels around it
CLASSES = ("Unburned", "Low", "Moderate", "High")

Key = tuple[str, str]  # (fire, tile)


@dataclass(frozen=True)
class Trial:
    name: str
    crop: int = 256
    weight_power: float = 1.0
    epochs: int = 30
    seed: int = 0
    dice_weight: float = 2.0
    learning_rate: float = 3e-4
    crops_per_epoch: int | None = None  # None: about as many labelled pixels as all tiles hold
    workers: int = 6  # more need too much memory on a computer with 32 GB


def keys(split: str) -> list[Key]:
    if split not in (splits.TRAIN, splits.VALIDATION):
        raise ValueError("only training and validation fires (CLAUDE.md, invariant 3)")
    return [(t.fire, t.tile) for t in splits.read_tiles() if t.split == split]


def beside(key: Key, right: int, up: int) -> Key:
    epsg, col, row = key[1].split("-")
    return key[0], f"{epsg}-{int(col) + right:04d}-{int(row) + up:04d}"


# --- Training ---------------------------------------------------------------------------------


class Crops(torch.utils.data.Dataset):  # type: ignore[type-arg]
    """A crop at a random place around each tile, with its real neighbours.

    The crop always holds the whole tile. Parts without a chip are 0 (the mean) and Ignore.
    """

    def __init__(self, trial: Trial) -> None:
        self.trial = trial
        self.keys = keys(splits.TRAIN)
        self.known = set(self.keys)

    def __len__(self) -> int:
        return len(self.keys)

    def __getitem__(self, number: int) -> tuple[torch.Tensor, torch.Tensor]:
        epoch, index = divmod(number, len(self.keys))
        rng = np.random.default_rng([self.trial.seed, epoch, index])
        size, key = self.trial.crop, self.keys[index]
        values = np.full((25, size, size), np.nan, np.float32)
        labels = np.zeros((size, size), np.uint8)
        left, top = (int(v) for v in rng.integers(0, size - TILE + 1, 2))
        reach = (size - 1) // TILE + 1
        for right in range(-reach, reach + 1):
            for up in range(-reach, reach + 1):
                x, y = left + right * TILE, top - up * TILE  # rows of the grid go up
                x0, x1 = max(x, 0), min(x + TILE, size)
                y0, y1 = max(y, 0), min(y + TILE, size)
                neighbour = beside(key, right, up)
                if x0 >= x1 or y0 >= y1 or neighbour not in self.known:
                    continue
                chip = load_chip(chips.CHIPS_DIR / neighbour[0] / f"{neighbour[1]}.npz")
                label = chip.label_optical.copy()
                label[~np.isfinite(chip.optical).all(axis=0)] = 0
                inside = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
                values[:, y0:y1, x0:x1] = chip.optical[:, inside[0], inside[1]]
                labels[y0:y1, x0:x1] = label[inside]
        values, labels = augment(values, labels, "optical", rng)
        return (
            torch.from_numpy(NORM.apply(np.ascontiguousarray(values))),
            torch.from_numpy(labels.astype(np.int64)),
        )


class Order(torch.utils.data.Sampler[int]):
    """Another random order in each epoch. The epoch travels inside the number (ADR 0021)."""

    def __init__(self, total: int, count: int, seed: int) -> None:
        self.total, self.count, self.seed, self.epoch = total, count, seed, 0

    def __len__(self) -> int:
        return self.count

    def __iter__(self) -> Iterator[int]:
        order = np.random.default_rng([self.seed, self.epoch]).permutation(self.total)
        return iter((self.epoch * self.total + order[: self.count]).tolist())


def train(trial: Trial) -> Path:
    from terrascan.ml.train import make_loss

    result = OUT / f"{trial.name}.json"
    if result.exists():
        raise SystemExit(f"{result} exists: choose another name, or delete it first")
    OUT.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(trial.seed)
    torch.backends.cudnn.benchmark = True
    cuda = torch.device("cuda")
    batch = max(1, 16 * TILE**2 // trial.crop**2)
    data = Crops(trial)
    count = trial.crops_per_epoch or (len(data) if trial.crop == TILE else 1600)
    order = Order(len(data), count, trial.seed)
    loader = torch.utils.data.DataLoader(
        data,
        sampler=order,
        batch_size=batch,
        drop_last=True,
        num_workers=trial.workers,
        prefetch_factor=1,
        pin_memory=True,
        persistent_workers=True,
    )
    validation = load_validation()
    model = build_model("optical").to(cuda)
    weights = [0.0, *(w**trial.weight_power for w in CLASS_WEIGHTS[1:])]
    loss_of = make_loss(weights, 5, trial.dice_weight, cuda)
    optimiser = torch.optim.AdamW(model.parameters(), lr=trial.learning_rate, weight_decay=1e-4)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimiser,
        max_lr=trial.learning_rate,
        total_steps=trial.epochs * len(loader),
        pct_start=0.1,
    )
    history: list[dict[str, float]] = []
    for epoch in range(trial.epochs):
        started = time.perf_counter()
        order.epoch = epoch
        model.train()
        losses = []
        for values, labels in loader:
            values, labels = values.to(cuda, non_blocking=True), labels.to(cuda, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                logits = model(values)
            loss = loss_of(logits.float(), labels)
            optimiser.zero_grad(set_to_none=True)
            loss.backward()
            optimiser.step()
            schedule.step()
            losses.append(float(loss.detach()))
        predicted = classes(logits_of(model, validation), validation)
        score = confusion(predicted, validation).mean_iou()
        if score > max((h["mIoU"] for h in history), default=-1.0):
            torch.save(model.state_dict(), OUT / f"{trial.name}.pt")
        history.append({"epoch": epoch, "loss": float(np.mean(losses)), "mIoU": score})
        print(
            f"{trial.name} {epoch + 1}/{trial.epochs} loss {history[-1]['loss']:.4f} "
            f"mIoU {score:.4f} in {time.perf_counter() - started:.0f} s",
            flush=True,
        )
    result.write_text(json.dumps({"trial": asdict(trial), "history": history}, indent=1))
    return result


# --- Scoring on the validation fires ----------------------------------------------------------


def load_validation(fires: int | None = None) -> dict[Key, tuple[Any, Any, Any]]:
    """(normalised channels, usable pixels, labels) per tile. fires: only the first few."""

    def read(key: Key) -> tuple[Key, tuple[Any, Any, Any]]:
        chip = load_chip(chips.CHIPS_DIR / key[0] / f"{key[1]}.npz")
        usable = np.isfinite(chip.optical).all(axis=0)
        return key, (NORM.apply(chip.optical).astype(np.float16), usable, chip.label_optical)

    wanted = keys(splits.VALIDATION)
    if fires is not None:
        some = sorted({fire for fire, _ in wanted})[:fires]
        wanted = [k for k in wanted if k[0] in some]
    with ThreadPoolExecutor(8) as pool:
        return dict(pool.map(read, wanted))


def with_neighbours(data: dict[Key, tuple[Any, Any, Any]], key: Key, size: int) -> Any:
    """The tile in the middle of size x size pixels: real neighbours, mirrored where none is."""
    halo = (size - TILE) // 2
    values = np.pad(data[key][0], ((0, 0), (halo, halo), (halo, halo)), "reflect")
    # place in the picture, and which part of the neighbour goes there
    before, middle, after = slice(0, halo), slice(halo, halo + TILE), slice(halo + TILE, size)
    last, whole, first = slice(TILE - halo, TILE), slice(0, TILE), slice(0, halo)
    place = {-1: (before, last), 0: (middle, whole), 1: (after, first)}
    for right in (-1, 0, 1):
        for up in (-1, 0, 1):
            other = beside(key, right, up)
            if halo and (right or up) and other in data:
                (xs, from_x), (ys, from_y) = place[right], place[-up]
                values[:, ys, xs] = data[other][0][:, from_y, from_x]
    return values


def logits_of(
    model: torch.nn.Module, data: dict[Key, tuple[Any, Any, Any]], size: int = INPUT
) -> dict[Key, Any]:
    """Logits of the four classes for every tile."""
    model.eval().cuda()
    halo, names, found = (size - TILE) // 2, list(data), {}
    batch = max(1, 24 * INPUT**2 // size**2)
    for start in range(0, len(names), batch):
        part = names[start : start + batch]
        values = torch.from_numpy(np.stack([with_neighbours(data, k, size) for k in part]))
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            logits = model(values.cuda().float()).float()
        core = logits[:, 1:, halo : halo + TILE, halo : halo + TILE]
        found.update(zip(part, core.half().cpu().numpy(), strict=True))
    return found


def classes(
    logits: dict[Key, Any], data: dict[Key, tuple[Any, Any, Any]], correction: float = 0.0
) -> dict[Key, Any]:
    """Class per pixel. correction takes back a share of the class weights after training."""
    shift = correction * np.log(np.asarray(CLASS_WEIGHTS[1:], np.float32))[:, None, None]
    found = {}
    for key, values in logits.items():
        best = (np.argmax(values - shift, axis=0) + 1).astype(np.uint8)
        best[~data[key][1]] = 0
        found[key] = best
    return found


def confusion(predicted: dict[Key, Any], data: dict[Key, tuple[Any, Any, Any]]) -> Confusion:
    total = Confusion(4)
    for key, values in predicted.items():
        total.add(data[key][2], values)
    return total


def class_changes(predicted: dict[Key, Any]) -> tuple[float, float]:
    """Share of neighbouring burned pixels with another class: across a tile edge, and inside.

    A map without square edges has about the same share in both.
    """
    changed, seen = np.zeros(2), np.zeros(2)
    for key, here in predicted.items():
        # the neighbour to the right, then the one below, turned so that both meet in a column
        for right, up, turn in ((1, 0, lambda t: t), (0, -1, np.transpose)):
            there = predicted.get(beside(key, right, up))
            if there is None:
                continue
            mine = turn(here)
            pairs = ((mine[:, -1], turn(there)[:, 0]), (mine[:, -9], mine[:, -8]))
            for place, (a, b) in enumerate(pairs):
                counted = (a > 0) & (b > 0) & ((a > 1) | (b > 1))
                changed[place] += (a != b)[counted].sum()
                seen[place] += counted.sum()
    across, within = changed / np.maximum(seen, 1)
    return float(across), float(within)


def summary(predicted: dict[Key, Any], data: dict[Key, tuple[Any, Any, Any]]) -> dict[str, float]:
    total = confusion(predicted, data)
    row = {"mIoU": total.mean_iou()}
    row |= {f"IoU {name}": total.iou(c) or 0.0 for c, name in enumerate(CLASSES, 1)}
    for c, name in enumerate(CLASSES[1:], 2):
        # 1 means: as much ground gets this class as the labels have
        row[f"{name}, map / label"] = total.matrix[1:, c].sum() / total.matrix[c].sum()
    row["changes at tile edge"], row["changes inside"] = class_changes(predicted)
    return row


def live_model() -> torch.nn.Module:
    from terrascan.ml.gate import read_registry

    run = read_registry()["optical"]["mlflow_run_id"]
    weights = ROOT / "data" / "models" / "optical" / str(run) / "best.pt"
    return load_weights(build_model("optical", pretrained=False), str(weights))


def trial_model(name: str) -> torch.nn.Module:
    return load_weights(build_model("optical", pretrained=False), str(OUT / f"{name}.pt"))


def saved_trials() -> dict[str, dict[str, Any]]:
    found = (json.loads(p.read_text(encoding="utf-8")) for p in sorted(OUT.glob("*.json")))
    return {f["trial"]["name"]: f for f in found}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train one trial model for T-9.10.")
    parser.add_argument("name")
    parser.add_argument("--crop", type=int, default=256)
    parser.add_argument("--weight-power", type=float, default=1.0)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--dice-weight", type=float, default=2.0)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--crops-per-epoch", type=int, default=None)
    parser.add_argument("--workers", type=int, default=6)
    train(Trial(**vars(parser.parse_args())))
