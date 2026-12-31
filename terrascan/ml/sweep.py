"""Small hyperparameter sweeps (T-4.3, T-4.4, ADR 0021).

    python -m terrascan.ml.sweep optical            # at most 10 runs
    python -m terrascan.ml.sweep radar              # a short sweep

Each run changes one setting from the default, so the effect of each setting can be read
off. Runs already in MLflow with the same settings are not trained again. The best run is
the one with the best validation mIoU, never a test score.
"""

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from typing import Any

from terrascan.ml.models import Kind
from terrascan.ml.train import TrainConfig

MAX_RUNS = 10

CHANGES: dict[str, list[dict[str, Any]]] = {
    "optical": [
        {},
        {"learning_rate": 1e-4},
        {"learning_rate": 1e-3},
        {"dice_weight": 0.0},
        {"dice_weight": 0.5},
        {"dice_weight": 2.0},
        {"weight_decay": 1e-3},
        {"batch_size": 8},
        {"batch_size": 32},
        {"seed": 1},  # how much a score moves by chance alone
    ],
    "radar": [{}, {"learning_rate": 1e-4}, {"learning_rate": 1e-3}, {"dice_weight": 0.0}],
}


def sweep_configs(kind: Kind, epochs: int) -> list[TrainConfig]:
    base = TrainConfig(kind, epochs=epochs)
    configs = [replace(base, **change) for change in CHANGES[kind]]
    if len(configs) > MAX_RUNS:
        raise ValueError(f"a sweep has at most {MAX_RUNS} runs")
    return configs


def config_key(config: TrainConfig) -> dict[str, str]:
    """The settings as MLflow stores them, to find runs already done."""
    return {k: str(v) for k, v in asdict(config).items()}


def is_run_of(params: Mapping[str, str], config: TrainConfig) -> bool:
    """Whether a run in MLflow had these settings. A setting it does not know had its default."""
    known = config_key(TrainConfig(config.kind)) | dict(params)
    return all(known[k] == v for k, v in config_key(config).items())


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - trains models
    import mlflow

    from terrascan.ml.tracking import tracking_uri
    from terrascan.ml.train import train

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("kind", choices=["optical", "radar"])
    parser.add_argument("--epochs", type=int, default=30)
    args = parser.parse_args(argv)
    mlflow.set_tracking_uri(tracking_uri())
    done = mlflow.search_runs(
        experiment_names=[f"{args.kind}-unet"],
        filter_string="attributes.status = 'FINISHED'",
        output_format="list",
    )
    results = []
    for config in sweep_configs(args.kind, args.epochs):
        key = config_key(config)
        previous = [r for r in done if is_run_of(r.data.params, config)]
        if previous:
            run = previous[0]
            results.append(
                (run.data.metrics.get("best_validation_mIoU", float("nan")), run.info.run_id, key)
            )
            continue
        result = train(config)
        results.append((result["best_validation_mIoU"], result["run_id"], key))
    for score, run_id, key in sorted(results, key=lambda r: -r[0]):
        changed = {
            k: v
            for k, v in key.items()
            if v != config_key(TrainConfig(args.kind, epochs=args.epochs))[k]
        }
        print(f"{score:.4f} {run_id} {changed or 'default'}")


if __name__ == "__main__":  # pragma: no cover
    main()
