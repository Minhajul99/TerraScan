"""Baselines the U-Nets must beat (spec §7.1, §7.2, §7.4, T-3.3 to T-3.5).

    python -m terrascan.ml.baselines

- dNBR thresholds: the classes of ADR 0011 applied to the initial dNBR. No training.
- Random Forest: per pixel on the 25 optical channels, trained on a class-balanced sample of
  at most 50,000 training pixels per class.
- Radar threshold: burned where the VH log ratio is on one side of a threshold. The side and
  the threshold are chosen on validation pixels, to give the best mean IoU of Unburned and
  Burned.

All are scored on the NL test fires and on validation, and logged to MLflow. A pixel without
input data gets no prediction, which counts as a miss (terrascan.ml.metrics).
"""

import argparse
import csv
import hashlib
import io
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.ensemble import RandomForestClassifier  # type: ignore[import-untyped]

from terrascan.ml.dataset import Chip, load_chip
from terrascan.ml.metrics import Confusion
from terrascan.pipeline.features import OPTICAL_CHANNELS, RADAR_CHANNELS
from terrascan.pipeline.indices import IGNORE, severity_class

OPTICAL_NAMES = ("ignore", "unburned", "low", "moderate", "high")
RADAR_NAMES = ("ignore", "unburned", "burned")
UNBURNED, BURNED = 1, 2
DNBR = OPTICAL_CHANNELS.index("dNBR")
VH_RATIO = RADAR_CHANNELS.index("VH_ratio")

THRESHOLDS = np.round(np.arange(-6.0, 6.0001, 0.05), 2)  # dB
FOREST_PER_CLASS = 50_000
FOREST_PARAMS: dict[str, Any] = {
    "n_estimators": 100,
    "max_depth": 20,
    "min_samples_leaf": 5,
    "random_state": 0,
    "n_jobs": -1,
}
SAMPLE_SEED = "terrascan-forest-1"

Labels = NDArray[np.uint8]


def dnbr_prediction(chip: Chip) -> Labels:
    """Baseline 1: the severity class of the initial dNBR. No data gives no prediction."""
    return severity_class(chip.optical[DNBR])


def radar_prediction(ratio: NDArray[np.float32], threshold: float, burned_below: bool) -> Labels:
    """Burned on one side of the threshold, Unburned on the other, none where NaN."""
    with np.errstate(invalid="ignore"):
        burned = ratio < threshold if burned_below else ratio >= threshold
    result = np.where(burned, BURNED, UNBURNED).astype(np.uint8)
    result[np.isnan(ratio)] = IGNORE
    return result


@dataclass(frozen=True)
class RadarThreshold:
    threshold: float
    burned_below: bool
    mean_iou: float


def tune_radar(unburned: NDArray[np.float32], burned: NDArray[np.float32]) -> RadarThreshold:
    """Best threshold and side for VH ratios of labelled pixels. NaN counts as a miss."""
    found = {}
    for name, values in (("u", unburned), ("b", burned)):
        finite = np.sort(values[np.isfinite(values)])
        found[name] = (finite, values.size - finite.size)
    best = RadarThreshold(0.0, True, -1.0)
    for burned_below in (True, False):
        for threshold in THRESHOLDS:
            confusion = Confusion(2)
            for label, (finite, missing) in ((UNBURNED, found["u"]), (BURNED, found["b"])):
                below = int(np.searchsorted(finite, threshold, side="left"))
                burned_count = below if burned_below else finite.size - below
                confusion.matrix[label] += [missing, finite.size - burned_count, burned_count]
            score = confusion.mean_iou()
            if score > best.mean_iou + 1e-12:
                best = RadarThreshold(float(threshold), burned_below, score)
    return best


def _seed(*parts: str) -> int:
    return int(hashlib.sha256("|".join((SAMPLE_SEED, *parts)).encode()).hexdigest()[:8], 16)


def pixel_table(chip: Chip) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    """(pixels, 25) features, and which pixels have every feature."""
    table = chip.optical.reshape(len(OPTICAL_CHANNELS), -1).T
    return table, np.isfinite(table).all(axis=1)


def tile_sample(
    key: str, chip: Chip, per_class: int
) -> tuple[NDArray[np.float32], NDArray[np.uint8]]:
    """Up to per_class random usable pixels of each class from one tile, the same every run."""
    table, usable = pixel_table(chip)
    labels = chip.label_optical.ravel()
    rng = np.random.default_rng(_seed(key))
    rows: list[NDArray[np.int64]] = []
    for c in range(1, len(OPTICAL_NAMES)):
        found = np.flatnonzero(usable & (labels == c))
        if found.size:
            rows.append(rng.choice(found, min(per_class, found.size), replace=False))
    picked = np.concatenate(rows) if rows else np.zeros(0, np.int64)
    return table[picked], labels[picked]


def balance(
    features: NDArray[np.float32], labels: NDArray[np.uint8], per_class: int
) -> tuple[NDArray[np.float32], NDArray[np.uint8]]:
    """At most per_class pixels of each class, chosen at random but the same every run."""
    rng = np.random.default_rng(_seed("balance"))
    keep = []
    for c in np.unique(labels):
        rows = np.flatnonzero(labels == c)
        keep.append(rng.choice(rows, min(per_class, rows.size), replace=False))
    picked = np.sort(np.concatenate(keep)) if keep else np.zeros(0, np.int64)
    return features[picked], labels[picked]


def train_forest(
    features: NDArray[np.float32], labels: NDArray[np.uint8]
) -> RandomForestClassifier:
    forest = RandomForestClassifier(**FOREST_PARAMS)
    forest.fit(features, labels)
    return forest


def forest_prediction(forest: RandomForestClassifier, chip: Chip) -> Labels:
    """Baseline 2. Pixels missing any feature get no prediction."""
    table, usable = pixel_table(chip)
    result = np.zeros(table.shape[0], np.uint8)
    if usable.any():
        result[usable] = forest.predict(table[usable]).astype(np.uint8)
    return result.reshape(chip.label_optical.shape)


Predictor = Callable[[Chip], Labels]


@dataclass
class Scores:
    """Overall and per-fire confusion of one predictor."""

    n_classes: int
    overall: Confusion
    by_fire: dict[str, Confusion]

    @classmethod
    def empty(cls, n_classes: int) -> "Scores":
        return cls(n_classes, Confusion(n_classes), {})

    def add(self, fire: str, label: Labels, prediction: Labels) -> None:
        part = Confusion(self.n_classes)
        part.add(label, prediction)
        self.overall.merge(part)
        self.by_fire.setdefault(fire, Confusion(self.n_classes)).merge(part)


def read_chips(paths: Sequence[tuple[str, Path]], workers: int = 8) -> Iterator[tuple[str, Chip]]:
    """(fire, chip) pairs, read ahead in threads, in the given order."""
    with ThreadPoolExecutor(workers) as pool:
        yield from zip(
            (fire for fire, _ in paths), pool.map(load_chip, (p for _, p in paths)), strict=True
        )


def score(
    chips: Iterable[tuple[str, Chip]],
    optical: Mapping[str, Predictor],
    radar: Mapping[str, Predictor],
) -> dict[str, Scores]:
    """Score every predictor on every chip. Optical ones against optical labels, radar ones
    against radar labels."""
    scores = {n: Scores.empty(len(OPTICAL_NAMES) - 1) for n in optical}
    scores |= {n: Scores.empty(len(RADAR_NAMES) - 1) for n in radar}
    for fire, chip in chips:
        for name, predict in optical.items():
            scores[name].add(fire, chip.label_optical, predict(chip))
        for name, predict in radar.items():
            scores[name].add(fire, chip.label_radar, predict(chip))
    return scores


def fire_table(scores: Scores, names: Sequence[str]) -> str:
    """CSV of the metrics of each fire."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    columns = list(scores.overall.summary(names))
    writer.writerow(["fire", "labelled_pixels", *columns])
    for fire in sorted(scores.by_fire):
        confusion = scores.by_fire[fire]
        values = confusion.summary(names)
        writer.writerow(
            [fire, int(confusion.matrix[1:].sum()), *(round(values[c], 4) for c in columns)]
        )
    return out.getvalue()


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - needs the chips
    import mlflow

    from terrascan.labels import chips, splits
    from terrascan.ml.tracking import log_json, tracked_run

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)
    by_split: dict[str, list[tuple[str, Path]]] = defaultdict(list)
    for tile in splits.read_tiles():
        by_split[tile.split].append((tile.fire, chips.CHIPS_DIR / tile.fire / f"{tile.tile}.npz"))

    print("radar: collecting validation ratios", flush=True)
    ratios: dict[int, list[NDArray[np.float32]]] = {UNBURNED: [], BURNED: []}
    for _, chip in read_chips(by_split[splits.VALIDATION], args.workers):
        for label in ratios:
            ratios[label].append(chip.radar[VH_RATIO][chip.label_radar == label])
    tuned = tune_radar(np.concatenate(ratios[UNBURNED]), np.concatenate(ratios[BURNED]))
    print("radar:", tuned, flush=True)

    print("forest: sampling training pixels", flush=True)
    train = by_split[splits.TRAIN]
    per_tile = FOREST_PER_CLASS * 4 // max(len(train), 1) + 1
    parts = [
        tile_sample(str(path), chip, per_tile)
        for (_, chip), (_, path) in zip(read_chips(train, args.workers), train, strict=True)
    ]
    features, labels = balance(
        np.concatenate([p[0] for p in parts]),
        np.concatenate([p[1] for p in parts]),
        FOREST_PER_CLASS,
    )
    print("forest: training on", np.bincount(labels, minlength=5).tolist(), flush=True)
    forest = train_forest(features, labels)

    optical: dict[str, Predictor] = {
        "dnbr-thresholds": dnbr_prediction,
        "random-forest": lambda chip: forest_prediction(forest, chip),
    }
    radar: dict[str, Predictor] = {
        "radar-threshold": lambda chip: radar_prediction(
            chip.radar[VH_RATIO], tuned.threshold, tuned.burned_below
        )
    }
    results = {}
    for split in (splits.TEST, splits.VALIDATION):
        print("scoring", split, flush=True)
        results[split] = score(read_chips(by_split[split], args.workers), optical, radar)

    params: dict[str, dict[str, Any]] = {
        "dnbr-thresholds": {"thresholds": "0.10, 0.27, 0.66 (ADR 0011)"},
        "random-forest": FOREST_PARAMS
        | {"per_class": FOREST_PER_CLASS, "sample": np.bincount(labels, minlength=5).tolist()},
        "radar-threshold": {
            "threshold_db": tuned.threshold,
            "burned_below": tuned.burned_below,
            "validation_mIoU_when_tuned": round(tuned.mean_iou, 4),
        },
    }
    for name in [*optical, *radar]:
        names = OPTICAL_NAMES if name in optical else RADAR_NAMES
        with tracked_run("baselines", name, params[name]):
            for split, scores in results.items():
                summary = scores[name].overall.summary(names)
                mlflow.log_metrics({f"{split}_{k}": v for k, v in summary.items()})
                log_json(f"{split}_confusion.json", scores[name].overall.matrix.tolist())
                mlflow.log_text(fire_table(scores[name], names), f"{split}_by_fire.csv")
                print(name, split, {k: round(v, 3) for k, v in summary.items()}, flush=True)
            kingston = results[splits.TEST][name].by_fire.get("2025_684")
            if kingston is not None:
                mlflow.log_metric("kingston_mIoU", kingston.mean_iou())


if __name__ == "__main__":  # pragma: no cover
    main()
