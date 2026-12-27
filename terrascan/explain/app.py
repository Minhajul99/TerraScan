"""The explain service: one route, and only the API can reach it (spec §15.9).

It has no login, no database and no internet. It reads composites and weights from storage.
"""

import logging
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
import torch
from fastapi import FastAPI, HTTPException, Response
from numpy.typing import NDArray
from rasterio.io import MemoryFile

from terrascan.explain.contract import ExplainTask
from terrascan.ml.gradcam import CORE, gradcam
from terrascan.ml.models import build_model, load_weights
from terrascan.ml.normaliser import Normaliser
from terrascan.ml.onnx_model import ModelHashError, sha256_of
from terrascan.pipeline import s2
from terrascan.pipeline.features import optical_features
from terrascan.pipeline.storage import Storage, open_storage, weights_path
from terrascan.worker.settings import StorageSettings
from terrascan.worker.tile import STATS_FILE, read_optical

logger = logging.getLogger(__name__)
HEAT_COLOUR = (194, 24, 107)  # not a severity colour


@lru_cache(maxsize=1)
def _model(path: Path, sha256: str) -> torch.nn.Module:
    """The weights, only if their sha256 is the registered one (spec §15.4)."""
    if sha256_of(path) != sha256:
        raise ModelHashError(f"{path.parent.name}: the weights are not the registered file")
    return load_weights(build_model("optical", pretrained=False), str(path)).eval()


def _picture(heat: NDArray[np.float32]) -> bytes:
    """A PNG in one colour that is more transparent where there is less heat."""
    layers = [np.full(heat.shape, c, np.uint8) for c in HEAT_COLOUR]
    layers.append(np.rint(heat * 215).astype(np.uint8))
    with MemoryFile() as memory:
        with memory.open(
            driver="PNG", count=4, dtype="uint8", height=heat.shape[0], width=heat.shape[1]
        ) as file:
            file.write(np.stack(layers))
        return bytes(memory.read())


def explain(storage: Storage, task: ExplainTask) -> bytes | None:
    """The heat map of one tile. None when the model does not find the class there."""
    before, after = (read_optical(storage, path) for path in (task.before, task.after))
    values = optical_features(
        *(np.stack([view.reflectance(b) for b in s2.BANDS]) for view in (before, after))
    )
    usable = np.isfinite(values).all(axis=0)[CORE, CORE] & ~after.smoke_suspect[CORE, CORE]
    model = _model(
        storage.fetch(weights_path(task.model_version), task.weights_sha256), task.weights_sha256
    )
    inputs = Normaliser.from_file(STATS_FILE, "optical").apply(values)
    heat = gradcam(model, inputs, task.class_id, usable)
    return None if heat is None else _picture(heat)


def create_app(storage: Storage | None = None) -> FastAPI:
    storage = storage or open_storage(StorageSettings().location)
    app = FastAPI(openapi_url=None)
    one_at_a_time = Lock()  # each needs all processor cores and much memory

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/explain", response_class=Response)
    def run(task: ExplainTask) -> Response:
        try:
            with one_at_a_time:
                picture = explain(storage, task)
        except Exception as error:
            # The API hides this from the user. Paths and values stay in our log.
            logger.error("explain failed: %s", type(error).__name__)
            raise HTTPException(500, "failed") from None
        if picture is None:
            return Response(status_code=204)
        return Response(picture, media_type="image/png")

    return app
