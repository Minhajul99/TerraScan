"""MLflow tracking helper (T-3.1). Uses a throwaway local store."""

from pathlib import Path

import pytest

mlflow = pytest.importorskip("mlflow")

from terrascan.ml import tracking  # noqa: E402 - only when mlflow is installed


def test_run_records_code_and_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uri = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    monkeypatch.setenv("TERRASCAN_MLFLOW_TRACKING_URI", uri)
    monkeypatch.setattr(tracking, "MLFLOW_DIR", tmp_path)
    with tracking.tracked_run("unit-test", "one", {"alpha": 1}) as run:
        mlflow.log_metric("score", 0.5)
        tracking.log_json("matrix.json", [[1, 2], [3, 4]])
    stored = mlflow.get_run(run.info.run_id)
    assert stored.data.params == {"alpha": "1"}
    assert stored.data.metrics == {"score": 0.5}
    tags = stored.data.tags
    for key in ("git_commit", "git_dirty", "label_version", "split_tiles_sha256"):
        assert key in tags
    assert len(tags["git_commit"]) in (40, len("unknown"))
    assert (tmp_path / "artifacts").exists()


def test_dvc_hash(tmp_path: Path) -> None:
    pointer = tmp_path / "chips.dvc"
    assert tracking.dvc_hash(pointer) == "not tracked"
    pointer.write_text(
        "outs:\n- md5: 0123456789abcdef0123456789abcdef.dir\n  size: 10\n  nfiles: 2\n"
        "  hash: md5\n  path: chips\n",
        encoding="utf-8",
    )
    assert tracking.dvc_hash(pointer) == "0123456789abcdef0123456789abcdef.dir"


def test_default_store_is_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TERRASCAN_MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.setattr(tracking.TrackingSettings, "model_config", {"env_prefix": "TERRASCAN_"})
    uri = tracking.tracking_uri()
    assert uri.startswith("sqlite:///")
    assert uri.endswith("data/mlflow/mlflow.db")
