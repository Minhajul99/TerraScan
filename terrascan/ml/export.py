"""ONNX export with a parity test and a sha256 file (spec §7.6, T-4.6).

    python -m terrascan.ml.export optical RUN_ID
    python -m terrascan.ml.export radar RUN_ID

Exports the best weights of a training run to data/models/onnx/{version}.onnx with a fixed
(1, channels, 320, 320) input, writes {version}.onnx.sha256, and checks on 20 test tiles that
ONNX Runtime and PyTorch agree on at least 99.9% of the pixels.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import torch
from numpy.typing import NDArray

from terrascan.ml.models import CHANNELS, VERSIONS, Kind, build_model, load_weights, to_classes
from terrascan.ml.onnx_model import INPUT_PX, OnnxModel, pad_tile, sha256_of

ROOT = Path(__file__).resolve().parents[2]
ONNX_DIR = ROOT / "data" / "models" / "onnx"
OPSET = 17
PARITY_MIN = 0.999
PARITY_TILES = 20


def export_onnx(model: torch.nn.Module, kind: Kind, path: Path) -> str:
    """Write the model with a fixed input and return its sha256. The .sha256 file is written
    next to it."""
    model = model.eval().cpu()
    example = torch.zeros(1, CHANNELS[kind], INPUT_PX, INPUT_PX)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        model,
        (example,),
        str(path),
        opset_version=OPSET,
        input_names=["input"],
        output_names=["logits"],
        dynamo=False,
    )
    digest = sha256_of(path)
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest


def parity(
    model: torch.nn.Module, onnx_model: OnnxModel, inputs: Sequence[NDArray[np.float32]]
) -> float:
    """Share of pixels where both give the same class, over padded 320 x 320 inputs."""
    model = model.eval().cpu()
    same = total = 0
    for tile in inputs:
        padded = pad_tile(tile)
        with torch.no_grad():
            torch_classes = to_classes(model(torch.from_numpy(padded)[None]))[0].numpy()
        onnx_classes = np.argmax(onnx_model.logits(padded)[1:], axis=0) + 1
        same += int((torch_classes == onnx_classes).sum())
        total += torch_classes.size
    return same / total if total else float("nan")


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - needs a run
    import mlflow

    from terrascan.labels import splits
    from terrascan.ml.dataset import load_chip
    from terrascan.ml.normaliser import Normaliser
    from terrascan.ml.torch_data import inputs_and_labels
    from terrascan.ml.tracking import tracking_uri
    from terrascan.ml.train import STATS_FILE, tile_paths

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("kind", choices=["optical", "radar"])
    parser.add_argument("run_id")
    args = parser.parse_args(argv)
    kind: Kind = args.kind
    mlflow.set_tracking_uri(tracking_uri())
    tags = mlflow.get_run(args.run_id).data.tags
    weights = ROOT / tags["weights"]
    if sha256_of(weights) != tags["weights_sha256"]:
        raise SystemExit(f"{weights} does not match the sha256 in run {args.run_id}")
    model = load_weights(build_model(kind, pretrained=False), str(weights))
    path = ONNX_DIR / f"{VERSIONS[kind]}.onnx"
    digest = export_onnx(model, kind, path)
    normaliser = Normaliser.from_file(STATS_FILE, kind)
    test = tile_paths(splits.TEST)
    step = max(len(test) // PARITY_TILES, 1)
    inputs = [
        normaliser.apply(inputs_and_labels(load_chip(p), kind)[0])
        for p in test[::step][:PARITY_TILES]
    ]
    agreement = parity(model, OnnxModel(path, digest), inputs)
    print(f"{path.name} sha256 {digest}, parity {agreement:.5f} on {len(inputs)} tiles")
    if agreement < PARITY_MIN:
        raise SystemExit(f"parity {agreement:.5f} is below {PARITY_MIN}")


if __name__ == "__main__":  # pragma: no cover
    main()
