"""ONNX models on the CPU (spec §7.6). Shared by the export check, the CI gate and the worker.

A model file is checked against its sha256 before it is loaded (spec §15).
"""

import hashlib
from pathlib import Path

import numpy as np
import onnxruntime as ort  # type: ignore[import-untyped]
from numpy.typing import NDArray

from terrascan.pipeline.indices import IGNORE

ort.disable_telemetry_events()  # see also terrascan/__init__.py

INPUT_PX = 320
TILE_PX = 256
HALO_PX = (INPUT_PX - TILE_PX) // 2


class ModelHashError(RuntimeError):
    """The model file is not the one that was registered."""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def pad_tile(inputs: NDArray[np.float32]) -> NDArray[np.float32]:
    """(channels, 256, 256) to (channels, 320, 320) by mirroring the edges.

    Training chips have no neighbours. The worker gives the real halo instead.
    """
    halo = HALO_PX
    return np.pad(inputs, ((0, 0), (halo, halo), (halo, halo)), mode="reflect")


def class_and_certainty(
    logits: NDArray[np.float32],
) -> tuple[NDArray[np.uint8], NDArray[np.float32]]:
    """Class IDs from 1 up, and the probability of the chosen class.

    Logit 0 is Ignore. It was never trained, so it takes no part.
    """
    scores = logits[1:] - logits[1:].max(axis=0)
    shares = np.exp(scores)
    certainty = 1 / shares.sum(axis=0)  # the largest share is exp(0) = 1
    return (np.argmax(scores, axis=0) + 1).astype(np.uint8), certainty.astype(np.float32)


class OnnxModel:
    """One verified ONNX model with a fixed (1, channels, 320, 320) input."""

    def __init__(self, path: Path, sha256: str, threads: int = 0) -> None:
        found = sha256_of(path)
        if found != sha256:
            raise ModelHashError(f"{path.name}: sha256 {found} is not the registered {sha256}")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name

    def logits(self, inputs: NDArray[np.float32]) -> NDArray[np.float32]:
        """(channels, 320, 320) normalised input to (classes, 320, 320) logits."""
        result = self.session.run(None, {self.input_name: inputs[None].astype(np.float32)})
        return np.asarray(result[0][0], dtype=np.float32)

    def predict(
        self, inputs: NDArray[np.float32], usable: NDArray[np.bool_]
    ) -> tuple[NDArray[np.uint8], NDArray[np.float32]]:
        """Classes and certainty of the middle 256 x 256 of a (channels, 320, 320) input.

        The halo holds the real neighbours. Class 0 where usable (256, 256) is False.
        """
        core = slice(HALO_PX, HALO_PX + TILE_PX)
        classes, certainty = class_and_certainty(self.logits(inputs)[:, core, core])
        classes[~usable] = IGNORE
        return classes, certainty

    def predict_tile(
        self, inputs: NDArray[np.float32], usable: NDArray[np.bool_] | None = None
    ) -> NDArray[np.uint8]:
        """Classes of a (channels, 256, 256) tile: padded, predicted, cropped. 0 = none."""
        logits = self.logits(pad_tile(inputs))
        core = logits[1:, HALO_PX : HALO_PX + TILE_PX, HALO_PX : HALO_PX + TILE_PX]
        classes = (np.argmax(core, axis=0) + 1).astype(np.uint8)
        if usable is not None:
            classes[~usable] = IGNORE
        return classes
