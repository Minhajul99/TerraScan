"""Train a U-Net (spec §7.3, §7.4, T-4.2 to T-4.4, ADR 0021).

    python -m terrascan.ml.train optical
    python -m terrascan.ml.train radar --epochs 30

Trains on the training tiles of the frozen split, picks the epoch with the best validation
mIoU, stops early when it stops improving, and logs everything to MLflow. The best weights
go to data/models/{kind}/{run id}/best.pt, with their sha256 in the run.
"""

import argparse
import hashlib
import json
import math
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader

from terrascan.ml.metrics import Confusion
from terrascan.ml.models import CLASSES, Kind, build_model, to_classes
from terrascan.ml.normaliser import Normaliser
from terrascan.ml.torch_data import ChipDataset, EpochSampler

ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT / "data" / "models"
STATS_FILE = ROOT / "config" / "normalisation.json"


@dataclass(frozen=True)
class TrainConfig:
    kind: Kind
    epochs: int = 40
    batch_size: int = 16
    learning_rate: float = 3e-4
    weight_decay: float = 1e-4
    dice_weight: float = 1.0
    class_weight_power: float = 1.0  # 1: full class weights, 0.5: milder, 0: none (T-9.10)
    patience: int = 8  # epochs without a better validation mIoU before stopping
    workers: int = 6
    seed: int = 0
    max_train_tiles: int | None = None  # for quick trial runs only


def milder(class_weights: Sequence[float], power: float) -> list[float]:
    """The class weights to a power below 1, so rare classes count less. Ignore stays 0."""
    return [0.0, *(float(w**power) for w in class_weights[1:])]


def make_loss(
    class_weights: Sequence[float], n_classes: int, dice_weight: float, device: torch.device
) -> torch.nn.Module:
    """Cross-entropy with class weights plus Dice, both ignoring class 0 (spec §7.3)."""
    import segmentation_models_pytorch as smp

    weights = torch.tensor(class_weights, dtype=torch.float32, device=device)
    cross_entropy = torch.nn.CrossEntropyLoss(weight=weights, ignore_index=0)
    dice = smp.losses.DiceLoss(
        mode="multiclass", classes=list(range(1, n_classes)), ignore_index=0, from_logits=True
    )

    class Combined(torch.nn.Module):
        def forward(self, logits: torch.Tensor, labels: torch.Tensor) -> torch.Tensor:
            loss: torch.Tensor = cross_entropy(logits, labels) + dice_weight * dice(logits, labels)
            return loss

    return Combined()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(
    model: torch.nn.Module, loader: DataLoader[Any], n_classes: int, device: torch.device
) -> Confusion:
    """Confusion on the validation tiles. Pixels without input are Ignore in these labels."""
    model.eval()
    confusion = Confusion(n_classes - 1)
    for inputs, labels in loader:
        with (
            torch.no_grad(),
            torch.autocast(device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"),
        ):
            logits = model(inputs.to(device, non_blocking=True))
        confusion.add(labels.numpy(), to_classes(logits.float()).cpu().numpy())
    return confusion


def tile_paths(split: str) -> list[Path]:
    from terrascan.labels import chips, splits

    return [
        chips.CHIPS_DIR / t.fire / f"{t.tile}.npz" for t in splits.read_tiles() if t.split == split
    ]


def train(config: TrainConfig) -> dict[str, Any]:  # pragma: no cover - needs chips and a GPU
    import mlflow

    from terrascan.labels import splits
    from terrascan.ml.tracking import tracked_run

    torch.manual_seed(config.seed)
    np.random.seed(config.seed)  # some libraries read the global seed
    torch.backends.cudnn.benchmark = True
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    n_classes = CLASSES[config.kind]
    normaliser = Normaliser.from_file(STATS_FILE, config.kind)
    stats = json.loads(STATS_FILE.read_text(encoding="utf-8"))
    train_paths = tile_paths(splits.TRAIN)[: config.max_train_tiles]
    train_set = ChipDataset(train_paths, config.kind, normaliser, augmented=True, seed=config.seed)
    valid_set = ChipDataset(tile_paths(splits.VALIDATION), config.kind, normaliser)
    loader_args: dict[str, Any] = {
        "batch_size": config.batch_size,
        "num_workers": config.workers,
        "pin_memory": device.type == "cuda",
        "persistent_workers": config.workers > 0,
    }
    sampler = EpochSampler(len(train_set), config.seed)
    train_loader = DataLoader(train_set, sampler=sampler, drop_last=True, **loader_args)
    valid_loader = DataLoader(valid_set, shuffle=False, **loader_args)

    model = build_model(config.kind).to(device)
    class_weights = milder(stats["class_weights"][config.kind], config.class_weight_power)
    loss_fn = make_loss(class_weights, n_classes, config.dice_weight, device)
    optimiser = torch.optim.AdamW(
        model.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay
    )
    steps = config.epochs * len(train_loader)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimiser, max_lr=config.learning_rate, total_steps=steps, pct_start=0.1
    )
    params = asdict(config) | {
        "train_tiles": len(train_set),
        "validation_tiles": len(valid_set),
        "device": torch.cuda.get_device_name(0) if device.type == "cuda" else "cpu",
        "torch": torch.__version__,
    }
    best: dict[str, Any] = {"mIoU": -1.0, "epoch": -1}
    with tracked_run(
        f"{config.kind}-unet", f"{config.kind}-lr{config.learning_rate}", params
    ) as run:
        folder = MODELS_DIR / config.kind / run.info.run_id
        folder.mkdir(parents=True, exist_ok=True)
        for epoch in range(config.epochs):
            started = time.perf_counter()
            sampler.set_epoch(epoch)
            model.train()
            losses = []
            for inputs, labels in train_loader:
                inputs = inputs.to(device, non_blocking=True)
                labels = labels.to(device, non_blocking=True)
                with torch.autocast(
                    device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"
                ):
                    logits = model(inputs)
                loss = loss_fn(logits.float(), labels)
                optimiser.zero_grad(set_to_none=True)
                loss.backward()
                optimiser.step()
                schedule.step()
                losses.append(float(loss.detach()))
            confusion = validate(model, valid_loader, n_classes, device)
            score = confusion.mean_iou()
            metrics = {
                "train_loss": float(np.mean(losses)),
                "validation_mIoU": score,
                "epoch_seconds": time.perf_counter() - started,
                "learning_rate": schedule.get_last_lr()[0],
            }
            mlflow.log_metrics(metrics, step=epoch)
            print(epoch, {k: round(v, 4) for k, v in metrics.items()}, flush=True)
            if not math.isnan(score) and score > best["mIoU"]:
                best = {"mIoU": score, "epoch": epoch}
                torch.save(model.state_dict(), folder / "best.pt")
            elif epoch - best["epoch"] >= config.patience:
                print(f"no better validation mIoU for {config.patience} epochs: stopping")
                break
        weights = folder / "best.pt"
        result = {
            "run_id": run.info.run_id,
            "best_validation_mIoU": best["mIoU"],
            "best_epoch": best["epoch"],
            "weights": str(weights.relative_to(ROOT)),
            "weights_sha256": file_sha256(weights),
        }
        mlflow.log_metrics({"best_validation_mIoU": best["mIoU"], "best_epoch": best["epoch"]})
        mlflow.set_tags({"weights": result["weights"], "weights_sha256": result["weights_sha256"]})
    return result


def parse(argv: Sequence[str] | None) -> TrainConfig:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("kind", choices=["optical", "radar"])
    defaults = TrainConfig("optical")
    for name, value in asdict(defaults).items():
        if name != "kind":
            kind = int if name == "max_train_tiles" else type(value)
            parser.add_argument(f"--{name.replace('_', '-')}", type=kind, default=value)
    args = vars(parser.parse_args(argv))
    return replace(defaults, **args)


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover
    print(train(parse(argv)))


if __name__ == "__main__":  # pragma: no cover
    main()
