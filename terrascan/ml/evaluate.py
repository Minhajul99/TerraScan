"""Test-set evaluation of the U-Nets against the baselines (spec §9.1, T-4.5, gates G3, G4).

    python -m terrascan.ml.evaluate OPTICAL_RUN_ID RADAR_RUN_ID

Scores both U-Nets on the NL test tiles and on validation, with the same code and rules as
the baselines (ADR 0020), and compares them with the latest baseline runs in MLflow. Each
tile is predicted as the shipped model sees it: padded to 320 x 320, then cropped.
"""

import argparse
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch
from numpy.typing import NDArray

from terrascan.ml.dataset import Chip
from terrascan.ml.models import Kind, to_classes
from terrascan.ml.onnx_model import HALO_PX, TILE_PX, pad_tile
from terrascan.ml.torch_data import Normaliser
from terrascan.pipeline.indices import IGNORE

ROOT = Path(__file__).resolve().parents[2]
KINGSTON = "2025_684"  # the case study fire


def unet_predictor(
    model: torch.nn.Module, kind: Kind, normaliser: Normaliser, device: torch.device
) -> Callable[[Chip], NDArray[np.uint8]]:
    """Prediction per chip. Pixels missing any input get no prediction (ADR 0020)."""
    model.eval().to(device)

    def predict(chip: Chip) -> NDArray[np.uint8]:
        values = chip.optical if kind == "optical" else chip.radar
        usable = np.isfinite(values).all(axis=0)
        padded = torch.from_numpy(pad_tile(normaliser.apply(values)))[None].to(device)
        with torch.no_grad():
            classes = np.asarray(to_classes(model(padded))[0].cpu().numpy(), dtype=np.uint8)
        core = classes[HALO_PX : HALO_PX + TILE_PX, HALO_PX : HALO_PX + TILE_PX].copy()
        core[~usable] = IGNORE
        return core

    return predict


def gates(test_miou: Mapping[str, float]) -> dict[str, bool]:
    """G3: the optical U-Net beats both optical baselines. G4: the radar U-Net beats the
    radar threshold. Scores are test mIoU."""
    return {
        "G3": test_miou["optical-unet"]
        > max(test_miou["dnbr-thresholds"], test_miou["random-forest"]),
        "G4": test_miou["radar-unet"] > test_miou["radar-threshold"],
    }


def latest_baselines() -> dict[str, dict[str, Any]]:  # pragma: no cover - MLflow
    """Metrics and parameters of the newest run of each baseline."""
    import mlflow

    found: dict[str, dict[str, Any]] = {}
    runs = mlflow.search_runs(
        experiment_names=["baselines"], order_by=["start_time DESC"], output_format="list"
    )
    for run in runs:
        name = run.info.run_name
        if name not in found:
            found[name] = {"metrics": run.data.metrics, "params": run.data.params}
    return found


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - needs runs and chips
    from collections import defaultdict

    import mlflow

    from terrascan.labels import chips, splits
    from terrascan.ml import baselines
    from terrascan.ml.models import build_model, load_weights
    from terrascan.ml.onnx_model import sha256_of
    from terrascan.ml.tracking import log_json, tracked_run, tracking_uri
    from terrascan.ml.train import STATS_FILE

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("optical_run")
    parser.add_argument("radar_run")
    args = parser.parse_args(argv)
    mlflow.set_tracking_uri(tracking_uri())
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    predictors = {}
    runs: tuple[tuple[Kind, str], ...] = (("optical", args.optical_run), ("radar", args.radar_run))
    for kind, run_id in runs:
        tags = mlflow.get_run(run_id).data.tags
        weights = ROOT / tags["weights"]
        if sha256_of(weights) != tags["weights_sha256"]:
            raise SystemExit(f"{weights} does not match the sha256 in run {run_id}")
        model = load_weights(build_model(kind, pretrained=False), str(weights))
        normaliser = Normaliser.from_file(STATS_FILE, kind)
        predictors[kind] = unet_predictor(model, kind, normaliser, device)
    base = latest_baselines()
    radar_params = base["radar-threshold"]["params"]
    threshold = float(radar_params["threshold_db"])
    burned_below = radar_params["burned_below"] == "True"
    optical = {"optical-unet": predictors["optical"], "dnbr-thresholds": baselines.dnbr_prediction}
    radar = {
        "radar-unet": predictors["radar"],
        "radar-threshold": lambda chip: baselines.radar_prediction(
            chip.radar[baselines.VH_RATIO], threshold, burned_below
        ),
    }
    by_split: dict[str, list[tuple[str, Path]]] = defaultdict(list)
    for tile in splits.read_tiles():
        by_split[tile.split].append((tile.fire, chips.CHIPS_DIR / tile.fire / f"{tile.tile}.npz"))
    results = {
        split: baselines.score(baselines.read_chips(by_split[split]), optical, radar)
        for split in (splits.TEST, splits.VALIDATION)
    }
    test_miou = {name: s.overall.mean_iou() for name, s in results[splits.TEST].items()}
    test_miou["random-forest"] = float(base["random-forest"]["metrics"]["test_mIoU"])
    decided = gates(test_miou)
    params = {
        "optical_run": args.optical_run,
        "radar_run": args.radar_run,
        "radar_threshold_db": threshold,
    }
    with tracked_run("test-evaluation", "unets-vs-baselines", params):
        for split, scores in results.items():
            for name, s in scores.items():
                names = baselines.OPTICAL_NAMES if name in optical else baselines.RADAR_NAMES
                mlflow.log_metrics(
                    {f"{name}.{split}_{k}": v for k, v in s.overall.summary(names).items()}
                )
                mlflow.log_text(baselines.fire_table(s, names), f"{name}/{split}_by_fire.csv")
                log_json(f"{name}/{split}_confusion.json", s.overall.matrix.tolist())
        mlflow.log_metrics({f"gate_{k}": float(v) for k, v in decided.items()})
        mlflow.log_metrics({f"test_mIoU.{k}": v for k, v in test_miou.items()})
        for name, s in results[splits.TEST].items():
            kingston = s.by_fire.get(KINGSTON)
            if kingston is not None:
                mlflow.log_metric(f"{name}.kingston_mIoU", kingston.mean_iou())
    print({k: round(v, 4) for k, v in test_miou.items()}, decided)


if __name__ == "__main__":  # pragma: no cover
    main()
