"""Model registration: only verified files become active (spec §15.4, T-5.9)."""

import hashlib
import os
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from terrascan.ml.onnx_model import ModelHashError
from terrascan.ml.register import register
from terrascan.pipeline.storage import FolderStorage

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]

SHA = hashlib.sha256(b"a model").hexdigest()


def active(live: Any) -> list[tuple[str, str]]:
    with live.admin.connect() as db:
        rows = db.execute(text("SELECT kind, id FROM model_versions WHERE active ORDER BY kind"))
        return [(r.kind, r.id) for r in rows]


def test_a_new_version_replaces_the_active_one(live: Any, tmp_path: Path) -> None:
    (tmp_path / "onnx").mkdir()
    (tmp_path / "onnx/sev-2.onnx").write_bytes(b"a model")
    (tmp_path / "optical/run").mkdir(parents=True)
    (tmp_path / "optical/run/best.pt").write_bytes(b"weights")
    storage = FolderStorage(tmp_path / "blob")
    entry: dict[str, str | float] = {
        "version": "sev-2",
        "onnx_sha256": SHA,
        "mlflow_run_id": "run",
        "regression_mIoU": 0.5,
        "weights_sha256": hashlib.sha256(b"weights").hexdigest(),
    }
    for _ in range(2):  # running it again changes nothing
        assert register(live.admin, storage, {"optical": entry}, tmp_path) == ["sev-2"]
    assert active(live) == [("sar", "sar-1"), ("sev", "sev-2")]
    assert (tmp_path / "blob/models/sev-2/model.onnx").read_bytes() == b"a model"
    assert (tmp_path / "blob/models/sev-2/weights.pt").read_bytes() == b"weights"


def test_a_changed_file_is_refused(live: Any, tmp_path: Path) -> None:
    (tmp_path / "onnx").mkdir()
    (tmp_path / "onnx/sev-2.onnx").write_bytes(b"another model")
    storage = FolderStorage(tmp_path / "blob")
    with pytest.raises(ModelHashError):
        register(
            live.admin,
            storage,
            {"optical": {"version": "sev-2", "onnx_sha256": SHA}},
            tmp_path,
        )
    assert active(live) == [("sar", "sar-1"), ("sev", "sev-1")]
    assert not list((tmp_path / "blob").rglob("*.*"))
