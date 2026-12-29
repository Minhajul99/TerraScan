"""How good were the first maps of the Kingston fire? (T-9.1)

    python -m terrascan.ml.early_maps

Makes the maps that a user would have got on some days of August and September 2025, with
the code of the worker. Compares burned or not with the labels from the next summer. The
labels show the whole burn, so ground that burned later counts as missed on the early days.

This only looks at a test fire. Never choose or tune anything with it (ADR 0005).
"""

import shutil
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import rasterio
from numpy.typing import NDArray

from terrascan.grid.tiling import TileId, group_of
from terrascan.ml.metrics import Confusion
from terrascan.pipeline.isolate import run_many
from terrascan.pipeline.storage import model_path
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import Window, fire_windows
from terrascan.worker.group import process_group
from terrascan.worker.tile import CachedComposite, ModelRef, TileOutput, TileSpec, usable_cache

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "data/interim/early_maps"
KINGSTON = "2025_684"
START, END = date(2025, 8, 3), date(2025, 8, 25)
# From terrascan.ml.first_estimate. While the fire burns, every image after the first day
# counts. Once it is over, only images from its last day on, like the windows of the API.
KINGSTON_MOMENTS = (
    ("15 Aug, day 12", Window(date(2025, 8, 4), date(2025, 8, 15))),
    ("18 Aug, day 15", Window(date(2025, 8, 4), date(2025, 8, 18))),
    ("27 Aug, day 24", Window(END, date(2025, 8, 27))),
    ("2 Sep, day 30", Window(END, date(2025, 9, 2))),
    ("24 Sep, day 52", fire_windows(START, END).post),
)
LAYERS = ("radar", "severity", "best")
NAMES = {"radar": "radar", "severity": "optical", "best": "both"}
WORKERS = 2  # groups of tiles, like the slots of the worker
TIMEOUT_S = 300.0  # without a sign of life


def as_burned(classes: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """0 no answer, 1 unburned, 2 burned. Every class above Unburned is burned."""
    return np.minimum(classes, 2).astype(np.uint8)


def summary_row(moment: str, name: str, scores: Confusion) -> str:
    """Mapped, burned ground found, marked ground that is right, and the overlap (IoU)."""
    labelled = int(scores.matrix[1:].sum())
    mapped = int(scores.matrix[1:, 1:].sum())
    hit, wrong, missed = (
        scores.true_positive(2),
        scores.false_positive(2),
        scores.false_negative(2),
    )
    if mapped == 0:
        return f"| {moment} | {name} | 0% | none | none | none |"
    right = f"{hit / (hit + wrong):.0%}" if hit + wrong else "none"
    found = f"{hit / (hit + missed):.0%}"
    overlap = f"{hit / (hit + wrong + missed):.2f}"
    return f"| {moment} | {name} | {mapped / labelled:.0%} | {found} | {right} | {overlap} |"


def map_group(
    tiles: Sequence[str], sev: ModelRef, sar: ModelRef
) -> Iterator[tuple[int, str, dict[str, str | None]]]:
    """The files of every tile for each moment. Neighbours share their downloads."""
    pre = fire_windows(START, END).pre
    cached: dict[str, tuple[CachedComposite, ...]] = dict.fromkeys(tiles, ())
    for n, (_, post) in enumerate(KINGSTON_MOMENTS):
        specs = [
            TileSpec(
                tile_id=tile, pre=pre, post=post, sensors=("s1", "s2"), sev=sev, sar=sar,
                pipeline_version=PIPELINE_VERSION, cached=usable_cache(cached[tile], pre, post),
                storage=str(WORK), today=date.today(),
            )
            for tile in tiles
        ]  # fmt: skip
        for place, made in run_many(process_group, specs, "early-maps", timeout_s=TIMEOUT_S):
            if not isinstance(made, TileOutput):
                raise RuntimeError(f"{tiles[place]}: {getattr(made, 'reason', made)}")
            cached[tiles[place]] += made.new_composites
            paths = {"radar": made.radar_path, "severity": made.severity_path}
            yield n, tiles[place], paths | {"best": made.best_path}


def score_files(label: NDArray[np.uint8], paths: dict[str, str | None]) -> dict[str, Confusion]:
    found = {}
    for name, path in paths.items():
        with rasterio.open(WORK / str(path)) as file:
            found[name] = Confusion(2)
            found[name].add(label, as_burned(file.read(1)))
    return found


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network and models
    import tomllib

    from terrascan.labels.chips import CHIPS_DIR
    from terrascan.labels.splits import TEST, read_tiles

    models = tomllib.loads((ROOT / "config/models.toml").read_text(encoding="utf-8"))
    refs = {k: ModelRef(m["version"], m["onnx_sha256"]) for k, m in models.items()}
    for ref in refs.values():
        target = WORK / model_path(ref.version)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / f"data/models/onnx/{ref.version}.onnx", target)
    tiles = [t.tile for t in read_tiles() if t.fire == KINGSTON and t.split == TEST]

    groups: dict[TileId, list[str]] = {}
    for tile in tiles:
        groups.setdefault(group_of(TileId.parse(tile))[0], []).append(tile)
    totals = [{layer: Confusion(2) for layer in LAYERS} for _ in KINGSTON_MOMENTS]

    def run(group: list[str]) -> list[tuple[int, dict[str, Confusion]]]:
        results = []
        for n, tile, paths in map_group(group, refs["optical"], refs["radar"]):
            with np.load(CHIPS_DIR / KINGSTON / f"{tile}.npz", allow_pickle=False) as data:
                results.append((n, score_files(data["label_radar"], paths)))
            print(KINGSTON_MOMENTS[n][0], tile, "done", flush=True)
        return results

    with ThreadPoolExecutor(WORKERS) as pool:
        for results in pool.map(run, groups.values()):
            for n, scores in results:
                for layer, found in scores.items():
                    totals[n][layer].merge(found)
    print(f"\n{len(tiles)} tiles\n")
    print("| Images until | Map | Mapped | Burned ground found | Marked ground right | IoU |")
    print("|---|---|---|---|---|---|")
    for n, (moment, _) in enumerate(KINGSTON_MOMENTS):
        for layer in LAYERS:
            print(summary_row(moment, NAMES[layer], totals[n][layer]))


if __name__ == "__main__":  # pragma: no cover
    main()
