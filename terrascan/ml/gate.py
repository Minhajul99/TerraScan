"""CI model gate on a fixed 50-tile regression set (spec §9.1, T-4.8, ADR 0021).

    python -m terrascan.ml.gate build                 # choose the 50 tiles, once
    python -m terrascan.ml.gate register optical      # record the exported model's score
    python -m terrascan.ml.gate check optical FILE    # fail if FILE scores > 0.01 lower

The tiles come from validation fires only, never test fires. config/models.toml holds, per
model, its version, the sha256 of its ONNX file and its regression mIoU.
"""

import argparse
import csv
import hashlib
import sys
import tomllib
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

from terrascan.ml.metrics import Confusion

ROOT = Path(__file__).resolve().parents[2]
REGRESSION_FILE = ROOT / "config" / "regression_tiles.csv"
REGISTRY_FILE = ROOT / "config" / "models.toml"
REGRESSION_TILES = 50
MAX_DROP = 0.01
SEED = "terrascan-regression-1"


def choose_regression(
    validation: Mapping[str, Sequence[str]], count: int = REGRESSION_TILES
) -> list[tuple[str, str]]:
    """(fire, tile) pairs: tiles taken in turn from each validation fire, so the set is
    spread over fires. The order is random but the same every run."""

    def key(text: str) -> str:
        return hashlib.sha256(f"{SEED}|{text}".encode()).hexdigest()

    queues = {f: sorted(tiles, key=key) for f, tiles in validation.items()}
    order = sorted(queues, key=key)
    chosen: list[tuple[str, str]] = []
    while len(chosen) < count and any(queues.values()):
        for fire in order:
            if queues[fire] and len(chosen) < count:
                chosen.append((fire, queues[fire].pop(0)))
    return chosen


def gate_passes(registered: float, candidate: float) -> bool:
    """A candidate may score at most MAX_DROP below the registered model."""
    return candidate >= registered - MAX_DROP


def write_registry(path: Path, entries: Mapping[str, Mapping[str, str | float]]) -> None:
    lines = [
        "# Registered models (spec §7.6, §9.1). Written by python -m terrascan.ml.gate register.",
        "",
    ]
    for kind in sorted(entries):
        lines.append(f"[{kind}]")
        for key, value in sorted(entries[kind].items()):
            lines.append(f'{key} = "{value}"' if isinstance(value, str) else f"{key} = {value}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def read_registry(path: Path = REGISTRY_FILE) -> dict[str, dict[str, str | float]]:
    if not path.exists():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def regression_miou(kind: str, onnx_path: Path, sha256: str) -> float:  # pragma: no cover
    """mIoU of an ONNX model on the regression tiles, scored as in ADR 0020."""
    import numpy as np

    from terrascan.labels import chips
    from terrascan.ml.dataset import load_chip
    from terrascan.ml.normaliser import Normaliser
    from terrascan.ml.onnx_model import OnnxModel
    from terrascan.ml.train import STATS_FILE

    model = OnnxModel(onnx_path, sha256)
    normaliser = Normaliser.from_file(STATS_FILE, kind)  # type: ignore[arg-type]
    confusion = Confusion(4 if kind == "optical" else 2)
    with REGRESSION_FILE.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            chip = load_chip(chips.CHIPS_DIR / row["fire"] / f"{row['tile']}.npz")
            values = chip.optical if kind == "optical" else chip.radar
            labels = chip.label_optical if kind == "optical" else chip.label_radar
            usable = np.isfinite(values).all(axis=0)
            confusion.add(labels, model.predict_tile(normaliser.apply(values), usable))
    return confusion.mean_iou()


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - needs chips
    from terrascan.labels import splits
    from terrascan.ml.export import ONNX_DIR
    from terrascan.ml.models import VERSIONS
    from terrascan.ml.onnx_model import sha256_of

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("step", choices=["build", "register", "check"])
    parser.add_argument("kind", nargs="?", choices=["optical", "radar"])
    parser.add_argument("candidate", nargs="?", type=Path)
    args = parser.parse_args(argv)
    if args.step == "build":
        validation: dict[str, list[str]] = defaultdict(list)
        for t in splits.read_tiles():
            if t.split == splits.VALIDATION:
                validation[t.fire].append(t.tile)
        chosen = choose_regression(validation)
        with REGRESSION_FILE.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(["fire", "tile"])
            writer.writerows(chosen)
        print(f"{len(chosen)} tiles from {len({f for f, _ in chosen})} validation fires")
        return
    registry = read_registry()
    if args.step == "register":
        path = ONNX_DIR / f"{VERSIONS[args.kind]}.onnx"
        digest = sha256_of(path)
        score = regression_miou(args.kind, path, digest)
        # Added by hand from the model card. It stays only while the file is the same.
        old = registry.get(args.kind, {})
        by_hand = ("mlflow_run_id", "weights_sha256") if old.get("onnx_sha256") == digest else ()
        registry[args.kind] = {k: old[k] for k in by_hand if k in old} | {
            "version": VERSIONS[args.kind],
            "onnx_sha256": digest,
            "regression_mIoU": round(score, 4),
        }
        write_registry(REGISTRY_FILE, registry)
        print(args.kind, registry[args.kind])
        return
    entry = registry[args.kind]
    candidate = args.candidate
    score = regression_miou(args.kind, candidate, sha256_of(candidate))
    registered = float(entry["regression_mIoU"])
    passed = gate_passes(registered, score)
    verdict = "pass" if passed else "FAIL"
    print(f"{args.kind}: candidate {score:.4f}, registered {registered:.4f}: {verdict}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":  # pragma: no cover
    main()
