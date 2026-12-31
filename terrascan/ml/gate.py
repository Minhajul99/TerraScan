"""CI model gate on a fixed 50-tile regression set (spec §9.1, T-4.8, ADR 0021).

    python -m terrascan.ml.gate build                 # choose the 50 tiles, once
    python -m terrascan.ml.gate register optical      # record the exported model's score
    python -m terrascan.ml.gate check optical FILE    # fail if FILE scores > 0.01 lower
    python -m terrascan.ml.gate ci                    # both registered models, in GitHub

The tiles come from validation fires only, never test fires. config/models.toml holds, per
model, its version, the sha256 of its ONNX file and its regression mIoU.

`ci` gets the tiles and models from Azure. It scores each registered model again. The score must
be the one in config/models.toml, and at most 0.01 below the model that was registered before.
"""

import argparse
import csv
import hashlib
import os
import subprocess
import sys
import tomllib
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from terrascan.ml.metrics import Confusion

ROOT = Path(__file__).resolve().parents[2]
REGRESSION_FILE = ROOT / "config" / "regression_tiles.csv"
REGISTRY_FILE = ROOT / "config" / "models.toml"
REGRESSION_TILES = 50
STATS_FILE = ROOT / "config" / "normalisation.json"
MAX_DROP = 0.01
ROUNDING = 0.0005  # another processor may round the last digits differently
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


def problem(
    entry: Mapping[str, str | float], before: Mapping[str, str | float] | None, score: float
) -> str | None:
    """Why a registered model may not go live, or None. before is the model it replaced."""
    registered = float(entry["regression_mIoU"])
    if not abs(score - registered) <= ROUNDING:  # also true for NaN
        return f"scores {score:.4f}, but config/models.toml says {registered:.4f}"
    if before is not None and not gate_passes(float(before["regression_mIoU"]), score):
        return f"scores {score:.4f}, more than {MAX_DROP} below {before['version']}"
    return None


def replaced(
    entry: Mapping[str, str | float], older: Iterable[Mapping[str, str | float]]
) -> Mapping[str, str | float] | None:
    """The newest older entry with another model file. Edits of the other fields do not count."""
    return next((o for o in older if o["onnx_sha256"] != entry["onnx_sha256"]), None)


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


def old_registries() -> list[dict[str, dict[str, str | float]]]:  # pragma: no cover - git
    """Every version of config/models.toml in the history, the newest first."""

    def git(*args: str) -> str:
        done = subprocess.run(  # noqa: S603 - fixed arguments, no user input
            ["git", *args],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        return done.stdout

    name = REGISTRY_FILE.relative_to(ROOT).as_posix()
    commits = git("log", "--format=%H", "--diff-filter=AM", "--", name).split()
    return [tomllib.loads(git("show", f"{commit}:{name}")) for commit in commits]


def ci() -> bool:  # pragma: no cover - needs Azure
    """Score both registered models with files from Azure. Needs no torch."""
    from terrascan import deploy
    from terrascan.ml.onnx_model import sha256_of
    from terrascan.ml.remote import RemoteError, fetch

    # TRAINING_URL: https://<account>.blob.core.windows.net/<container>
    base = os.environ["TRAINING_URL"].rstrip("/") + "/dvc/"
    # TRAINING_TOKEN is for a try on your own computer. GitHub has none and logs in.
    token = os.environ.get("TRAINING_TOKEN") or deploy.azure_token(
        os.environ, service="https://storage.azure.com"
    )
    headers = {"Authorization": f"Bearer {token}", "x-ms-version": "2023-11-03"}

    def read(path: str) -> bytes:
        answer = deploy.send("GET", base + path, headers)
        if answer.status != 200:
            raise RemoteError(f"Azure answered {answer.status} for {path}")
        return answer.body

    registry, history = read_registry(), old_registries()
    with REGRESSION_FILE.open(encoding="utf-8") as file:
        tiles = [f"labels-v1/{r['fire']}/{r['tile']}.npz" for r in csv.DictReader(file)]
    models = [f"onnx/{entry['version']}.onnx" for entry in registry.values()]
    new = fetch(read, ROOT / "data" / "chips.dvc", tiles)
    new += fetch(read, ROOT / "data" / "models.dvc", models)
    print(f"{len(tiles)} tiles and {len(models)} models, {new} of them from Azure")
    good = True
    for kind, entry in registry.items():
        path = ROOT / "data" / "models" / "onnx" / f"{entry['version']}.onnx"
        if sha256_of(path) != entry["onnx_sha256"]:
            wrong: str | None = "is not the file in config/models.toml"
        else:
            score = regression_miou(kind, path, str(entry["onnx_sha256"]))
            before = replaced(entry, (r[kind] for r in history if kind in r))
            wrong = problem(entry, before, score)
        print(f"{entry['version']}: {wrong or f'pass, {score:.4f}'}")
        good = good and wrong is None
    return good


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - needs chips
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("step", choices=["build", "register", "check", "ci"])
    parser.add_argument("kind", nargs="?", choices=["optical", "radar"])
    parser.add_argument("candidate", nargs="?", type=Path)
    args = parser.parse_args(argv)
    if args.step == "ci":
        sys.exit(0 if ci() else 1)

    from terrascan.labels import splits
    from terrascan.ml.export import ONNX_DIR
    from terrascan.ml.models import VERSIONS
    from terrascan.ml.onnx_model import sha256_of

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
