"""Files in Azure Blob Storage, with a container in memory (ADR 0035)."""

import hashlib
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

import numpy as np
import pytest
from azure.core.exceptions import ResourceNotFoundError
from pydantic import ValidationError

from terrascan.grid.tiling import TileId, tile_bounds
from terrascan.pipeline.blob import BlobStorage, Copies
from terrascan.pipeline.source import tile_geobox
from terrascan.pipeline.storage import FolderStorage, open_storage
from terrascan.worker.settings import StorageSettings

TILE = TileId.parse("32622-0128-2084")
URL = "https://terrascanfiles.blob.core.windows.net/terrascan"


@dataclass
class Download:
    data: bytes

    def readall(self) -> bytes:
        return self.data

    def readinto(self, file: IO[bytes]) -> int:
        return file.write(self.data)


@dataclass
class Container:
    blobs: dict[str, bytes] = field(default_factory=dict)
    downloads: int = 0

    def upload_blob(self, name: str, data: IO[bytes], overwrite: bool) -> None:
        assert overwrite  # a task that runs again writes the same file
        self.blobs[name] = data.read()

    def download_blob(self, name: str) -> Download:
        self.downloads += 1
        if name not in self.blobs:
            raise ResourceNotFoundError(name)
        return Download(self.blobs[name])

    def list_blob_names(self, name_starts_with: str) -> list[str]:
        return [name for name in self.blobs if name.startswith(name_starts_with)]

    def delete_blob(self, name: str) -> None:
        if self.blobs.pop(name, None) is None:
            raise ResourceNotFoundError(name)


@pytest.fixture
def container() -> Container:
    return Container()


@pytest.fixture
def storage(container: Any, tmp_path: Path) -> BlobStorage:
    return BlobStorage(container, tmp_path / "models", Copies(tmp_path / "files"))


def test_a_raster_comes_back_the_same(storage: BlobStorage, container: Container) -> None:
    data = np.arange(2 * 320 * 320, dtype=np.uint16).reshape(2, 320, 320)
    storage.write_raster("a/b.tif", data, tile_geobox(TILE), nodata=0)
    assert list(container.blobs) == ["a/b.tif"]
    np.testing.assert_array_equal(storage.read_raster("a/b.tif"), data)
    core = storage.read_box("a/b.tif", tile_bounds(TILE))
    np.testing.assert_array_equal(core, data[:, 32:-32, 32:-32])


def test_a_failed_write_leaves_nothing(storage: BlobStorage, container: Container) -> None:
    with pytest.raises(RuntimeError), storage.writing("a/b.tif") as part:
        part.write_bytes(b"half")
        raise RuntimeError
    assert not container.blobs
    assert not part.parent.exists()


def test_only_the_files_of_one_job_are_removed(storage: BlobStorage, container: Container) -> None:
    job, other = uuid.uuid4(), uuid.uuid4()
    kept = {f"jobs/{other}/best.tif", f"jobs/{job}0/best.tif", "models/sev-1/model.onnx"}
    for name in {f"jobs/{job}/best.tif", f"jobs/{job}/recovery-2026.tif", *kept}:
        container.blobs[name] = b"x"
    storage.remove_job(job)
    assert set(container.blobs) == kept
    storage.remove_job(job)  # again, after a worker that stopped halfway


def test_a_missing_file(storage: BlobStorage) -> None:
    with pytest.raises(FileNotFoundError, match=r"a/b\.tif"):
        storage.read_raster("a/b.tif")
    with pytest.raises(FileNotFoundError, match=r"a/b\.tif"):
        storage.fetch("a/b.tif", "0" * 64)


def test_a_model_is_downloaded_once(storage: BlobStorage, container: Container) -> None:
    container.blobs["models/sev-1/model.onnx"] = b"a model"
    sha256 = hashlib.sha256(b"a model").hexdigest()
    first = storage.fetch("models/sev-1/model.onnx", sha256)
    assert first.read_bytes() == b"a model"
    assert storage.fetch("models/sev-1/model.onnx", sha256) == first
    assert container.downloads == 1
    first.write_bytes(b"broken")
    assert storage.fetch("models/sev-1/model.onnx", sha256).read_bytes() == b"a model"
    assert [f.name for f in first.parent.iterdir()] == ["model.onnx"]


def test_a_finished_file_is_downloaded_once(storage: BlobStorage, container: Container) -> None:
    container.blobs["jobs/a/best.tif"] = b"a map"
    with ThreadPoolExecutor(8) as threads:  # a map asks for many tiles together
        found = set(threads.map(storage.finished, ["jobs/a/best.tif"] * 32))
    (file,) = found
    assert file.read_bytes() == b"a map"
    assert container.downloads == 1
    file.unlink()  # somebody cleaned the temporary folder
    assert storage.finished("jobs/a/best.tif").read_bytes() == b"a map"
    with pytest.raises(FileNotFoundError):
        storage.finished("jobs/a/other.tif")


def test_old_copies_make_room(tmp_path: Path) -> None:
    now = 0.0
    copies = Copies(tmp_path, max_bytes=25, clock=lambda: now)

    def save(target: Path) -> None:
        target.write_bytes(b"0123456789")

    for name in ("a", "b"):
        copies.get(name, save)
        now += 100
    copies.get("a", save)
    now += 100
    copies.get("c", save)
    assert {f.name for f in tmp_path.iterdir()} == {"a", "c"}  # b was not used for longest
    copies.get("d", save)
    copies.get("e", save)
    assert {f.name for f in tmp_path.iterdir()} == {"c", "d", "e"}  # these can still be open


@pytest.mark.parametrize("bad", ["../x.tif", "a/../x.tif", "/x.tif", "https://x/y.tif", ""])
def test_paths_are_checked_here_too(storage: BlobStorage, container: Container, bad: str) -> None:
    for use in (storage.read_raster, storage.finished, lambda p: storage.fetch(p, "")):
        with pytest.raises(ValueError, match="path"):
            use(bad)
    with pytest.raises(ValueError, match="path"), storage.writing(bad):
        pass
    assert container.downloads == 0


def test_the_location_chooses_the_storage(tmp_path: Path) -> None:
    assert open_storage(str(tmp_path)) == FolderStorage(tmp_path)
    found = open_storage(URL)
    assert isinstance(found, BlobStorage)
    assert found.container.url == URL
    assert open_storage(URL) is found  # one connection pool and one token


@pytest.mark.parametrize(
    "bad",
    [
        "http://terrascanfiles.blob.core.windows.net/terrascan",
        "https://terrascanfiles.blob.core.windows.net.evil.test/terrascan",
        "https://evil.test/terrascan",
        "https://user:key@terrascanfiles.blob.core.windows.net/terrascan",
        "https://terrascanfiles.blob.core.windows.net/terrascan?sv=1&sig=abc",
        "https://terrascanfiles.blob.core.windows.net/",
    ],
)
def test_the_token_goes_to_azure_only(bad: str) -> None:
    with pytest.raises(ValueError, match="container"):
        open_storage(bad)
    with pytest.raises(ValidationError) as error:
        StorageSettings.model_validate({"TERRASCAN_STORAGE_URL": bad})
    assert "sig=abc" not in str(error.value)


def test_the_url_wins_over_the_folder(tmp_path: Path) -> None:
    folder = {"TERRASCAN_STORAGE_DIR": tmp_path}
    assert StorageSettings.model_validate(folder).location == str(tmp_path.resolve())
    both = StorageSettings.model_validate(folder | {"TERRASCAN_STORAGE_URL": URL})
    assert both.location == URL
