"""The explain service opens only what the pipeline made (spec §15.4)."""

import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

torch = pytest.importorskip("torch")
pytest.importorskip("segmentation_models_pytorch")

from terrascan.explain.app import create_app  # noqa: E402
from terrascan.grid.tiling import TileId  # noqa: E402
from terrascan.ml.models import build_model  # noqa: E402
from terrascan.pipeline.s2 import BANDS  # noqa: E402
from terrascan.pipeline.source import tile_geobox  # noqa: E402
from terrascan.pipeline.storage import FolderStorage, weights_path  # noqa: E402

BEFORE = "composites/32622-0133-2071/s2/2025-06-19_2025-08-02/0.2.0/composite.tif"
AFTER = "composites/32622-0133-2071/s2/2025-08-20_2025-09-19/0.2.0/composite.tif"


@pytest.fixture
def task(tmp_path: Path) -> dict[str, Any]:
    storage, random = FolderStorage(tmp_path), np.random.default_rng(1)
    for path in (BEFORE, AFTER):
        data = random.integers(200, 4000, (len(BANDS) + 2, 320, 320)).astype(np.uint16)
        data[-2], data[-1] = 3, 0  # views, smoke
        storage.write_raster(path, data, tile_geobox(TileId(32622, 133, 2071)), nodata=None)
    torch.manual_seed(1)
    weights = tmp_path / weights_path("sev-1")
    weights.parent.mkdir(parents=True)
    torch.save(build_model("optical", pretrained=False).state_dict(), weights)
    digest = hashlib.sha256(weights.read_bytes()).hexdigest()
    return {
        "before": BEFORE,
        "after": AFTER,
        "class_id": 1,
        "model_version": "sev-1",
        "weights_sha256": digest,
    }


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(FolderStorage(tmp_path)))


def test_a_picture_per_class(client: TestClient, task: dict[str, Any]) -> None:
    answers = [client.post("/explain", json=task | {"class_id": c}) for c in (1, 2, 3, 4)]
    assert {a.status_code for a in answers} <= {200, 204}
    pictures = [a for a in answers if a.status_code == 200]
    assert pictures
    assert pictures[0].headers["content-type"] == "image/png"
    assert pictures[0].content.startswith(b"\x89PNG")


@pytest.mark.parametrize(
    "change",
    [
        {"before": "../secrets/composite.tif"},
        {"before": "composites/32622-0133-2071/s2/../../../../etc/passwd"},
        {"after": "https://evil.test/composite.tif"},
        {"model_version": "../sev-1"},
        {"class_id": 9},
        {"extra": 1},
    ],
)
def test_other_files_are_refused(
    client: TestClient, task: dict[str, Any], change: dict[str, Any]
) -> None:
    assert client.post("/explain", json=task | change).status_code == 422


def test_changed_weights_are_not_loaded(client: TestClient, task: dict[str, Any]) -> None:
    answer = client.post("/explain", json=task | {"weights_sha256": "0" * 64})
    assert (answer.status_code, answer.json()) == (500, {"detail": "failed"})
