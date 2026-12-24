"""Make the models of config/models.toml available to the workers (spec §7.6, §15.4).

    python -m terrascan.ml.register

Copies each ONNX file into the storage folder after its sha256 matches, writes it to the
model_versions table and makes it the active one of its kind. It connects as the admin,
because no app may change models.
"""

import re
import shutil
from pathlib import Path

from sqlalchemy import Engine, update
from sqlalchemy.dialects.postgresql import insert

from terrascan.db.engine import create_db_engine
from terrascan.db.models import ModelVersion
from terrascan.ml.gate import ROOT, read_registry
from terrascan.ml.onnx_model import ModelHashError, sha256_of
from terrascan.pipeline.storage import Storage, model_path
from terrascan.worker.settings import StorageSettings

ONNX_DIR = ROOT / "data" / "models" / "onnx"
CHIPS_POINTER = ROOT / "data" / "chips.dvc"
KINDS = {"optical": "sev", "radar": "sar"}


def chips_hash(pointer: Path = CHIPS_POINTER) -> str | None:
    """Hash of the training chips, from their DVC file."""
    if not pointer.exists():
        return None
    found = re.search(r"md5:\s*(\S+)", pointer.read_text(encoding="utf-8"))
    return found.group(1) if found else None


def register(
    engine: Engine,
    storage: Storage,
    registry: dict[str, dict[str, str | float]],
    onnx_dir: Path = ONNX_DIR,
) -> list[str]:
    """Copy, record and activate every model. Running it again changes nothing."""
    names = []
    for kind, entry in registry.items():
        version, sha256 = str(entry["version"]), str(entry["onnx_sha256"])
        target = storage.resolve(model_path(version))
        if not target.exists() or sha256_of(target) != sha256:
            part = storage.temporary(model_path(version))
            shutil.copyfile(onnx_dir / f"{version}.onnx", part)
            if sha256_of(part) != sha256:
                part.unlink()
                raise ModelHashError(f"{version}.onnx is not the registered file")
            part.replace(target)
        values = {
            "kind": KINDS[kind],
            "sha256": sha256,
            "mean_iou": entry.get("regression_mIoU"),
            "mlflow_run_id": entry.get("mlflow_run_id"),
            "dvc_data_hash": chips_hash(),
            "active": True,
        }
        with engine.begin() as db:
            db.execute(
                update(ModelVersion)
                .where(ModelVersion.kind == KINDS[kind], ModelVersion.id != version)
                .values(active=False)
            )
            db.execute(
                insert(ModelVersion)
                .values(id=version, **values)
                .on_conflict_do_update(index_elements=["id"], set_=values)
            )
        names.append(version)
    return names


def main() -> None:
    storage = Storage(StorageSettings().storage_dir)
    engine = create_db_engine()
    try:
        for name in register(engine, storage, read_registry()):
            print(f"{name} is active")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
