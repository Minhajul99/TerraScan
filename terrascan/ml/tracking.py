"""MLflow tracking (spec §6.5).

Local by default: a SQLite file and the artifacts under data/mlflow/, which git ignores.
TERRASCAN_MLFLOW_TRACKING_URI points elsewhere. The MLflow server is never public (spec §15).
Every run records the git commit, the data versions and the hashes of the frozen split and
statistics files, so a result leads back to its code and data.
"""

import hashlib
import json
import shutil
import subprocess
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import mlflow
from pydantic_settings import BaseSettings, SettingsConfigDict

from terrascan.labels import severity
from terrascan.pipeline.version import PIPELINE_VERSION

ROOT = Path(__file__).resolve().parents[2]
MLFLOW_DIR = ROOT / "data" / "mlflow"


class TrackingSettings(BaseSettings):
    """TERRASCAN_MLFLOW_TRACKING_URI, from the environment or the local .env file."""

    model_config = SettingsConfigDict(env_prefix="TERRASCAN_", env_file=".env", extra="ignore")

    mlflow_tracking_uri: str | None = None


def tracking_uri() -> str:
    configured = TrackingSettings().mlflow_tracking_uri
    return configured or f"sqlite:///{(MLFLOW_DIR / 'mlflow.db').as_posix()}"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"


def git_commit() -> dict[str, str]:
    """Commit and whether the working tree had changes. Unknown outside a git checkout."""

    executable = shutil.which("git")

    def git(*args: str) -> str:
        if executable is None:
            return ""
        done = subprocess.run(  # noqa: S603 - fixed arguments, no user input
            [executable, *args], cwd=ROOT, capture_output=True, text=True, timeout=30, check=False
        )
        return done.stdout.strip() if done.returncode == 0 else ""

    commit = git("rev-parse", "HEAD") or "unknown"
    dirty = "true" if git("status", "--porcelain", "--untracked-files=no") else "false"
    return {"git_commit": commit, "git_dirty": dirty}


def dvc_hash(pointer: Path) -> str:
    """The md5 that a .dvc file records for its data, or "not tracked" without one.

    The hash is the one from the last `dvc add`. `dvc status` shows whether the data has
    changed since.
    """
    if not pointer.exists():
        return "not tracked"
    for line in pointer.read_text(encoding="utf-8").splitlines():
        key, _, value = line.strip().removeprefix("- ").partition(":")
        if key == "md5" and value.strip():
            return value.strip()
    return "not tracked"


def data_tags() -> dict[str, str]:
    config = ROOT / "config"
    return {
        "label_version": str(severity.LABEL_VERSION),
        "pipeline_version": PIPELINE_VERSION,
        "split_tiles_sha256": file_sha256(config / "split_tiles.csv"),
        "normalisation_sha256": file_sha256(config / "normalisation.json"),
        "dvc_hash": dvc_hash(ROOT / "data" / "chips.dvc"),
    }


@contextmanager
def tracked_run(
    experiment: str, run_name: str, params: Mapping[str, Any]
) -> Iterator[mlflow.ActiveRun]:
    """Start a run with the code and data tags and the given parameters."""
    mlflow.set_tracking_uri(tracking_uri())
    found = mlflow.get_experiment_by_name(experiment)
    if found is None:
        MLFLOW_DIR.mkdir(parents=True, exist_ok=True)
        experiment_id = mlflow.create_experiment(
            experiment, artifact_location=(MLFLOW_DIR / "artifacts" / experiment).as_uri()
        )
    else:
        experiment_id = found.experiment_id
    tags = git_commit() | data_tags()
    with mlflow.start_run(experiment_id=experiment_id, run_name=run_name, tags=tags) as run:
        mlflow.log_params(dict(params))
        yield run


def log_json(name: str, content: object) -> None:
    """Log a small JSON artifact, such as a confusion matrix."""
    mlflow.log_text(json.dumps(content, indent=1), name)
