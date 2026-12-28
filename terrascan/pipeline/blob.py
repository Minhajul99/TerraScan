"""The files of the pipeline in Azure Blob Storage (ADR 0035).

Files are downloaded and uploaded whole. They are small, and GDAL cannot log in to Azure with
the identity of a container app.
"""

import hashlib
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import rasterio
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import ContainerClient, StorageStreamDownloader
from rasterio.io import MemoryFile

from terrascan import identity
from terrascan.pipeline.storage import Storage, checked, job_folder

MAX_COPIES_BYTES = 500_000_000  # a layer has up to about 15 MB
IN_USE_S = 60.0


class Copies:
    """Local copies of finished files. The ones that nobody used for longest go first."""

    def __init__(
        self,
        folder: Path,
        max_bytes: int = MAX_COPIES_BYTES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._folder = folder
        self._max_bytes = max_bytes
        self._clock = clock
        self._used: dict[str, tuple[float, int]] = {}  # last use and size
        self._busy: defaultdict[str, Lock] = defaultdict(Lock)
        self._lock = Lock()

    def get(self, path: str, save: Callable[[Path], None]) -> Path:
        """The copy. save writes it the first time, once, also when many ask together."""
        target = self._folder / path
        with self._lock:
            busy = self._busy[path]
        with busy:
            if path not in self._used or not target.exists():
                save(target)
            size = target.stat().st_size
            with self._lock:
                self._used[path] = (self._clock(), size)
                self._make_room()
        return target

    def _make_room(self) -> None:
        total = sum(size for _, size in self._used.values())
        for path, (used, size) in sorted(self._used.items(), key=lambda item: item[1][0]):
            # A file of the last minute could still be open.
            if total <= self._max_bytes or used > self._clock() - IN_USE_S:
                return
            (self._folder / path).unlink(missing_ok=True)
            del self._used[path]
            total -= size


def container_client(url: str) -> ContainerClient:
    # A tile has a few minutes for everything, so do not wait as long as the library would.
    return ContainerClient.from_container_url(
        url,
        credential=identity.credential(),
        connection_timeout=10,
        read_timeout=60,
        retry_total=3,
        initial_backoff=1,
        increment_base=2,
    )


@dataclass(frozen=True)
class BlobStorage(Storage):
    container: ContainerClient
    models: Path  # local copies, checked with their sha256
    copies: Copies

    @contextmanager
    def writing(self, path: str) -> Iterator[Path]:
        checked(path)
        with TemporaryDirectory(prefix="terrascan-") as folder:
            part = Path(folder) / "part"
            yield part
            with part.open("rb") as file:
                self.container.upload_blob(path, file, overwrite=True)

    def _download(self, path: str) -> StorageStreamDownloader[bytes]:
        try:
            return self.container.download_blob(checked(path))
        except ResourceNotFoundError:
            raise FileNotFoundError(path) from None

    @contextmanager
    def opened(self, path: str) -> Iterator[rasterio.DatasetReader]:
        with MemoryFile(self._download(path).readall()) as memory, memory.open() as file:
            yield file

    def fetch(self, path: str, sha256: str) -> Path:
        target = self.models / checked(path)
        if target.exists():
            with target.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() == sha256:
                    return target
        self._save(path, target)
        return target

    def finished(self, path: str) -> Path:
        return self.copies.get(checked(path), lambda target: self._save(path, target))

    def remove_job(self, job_id: uuid.UUID) -> None:
        for name in self.container.list_blob_names(name_starts_with=f"{job_folder(job_id)}/"):
            with suppress(ResourceNotFoundError):
                self.container.delete_blob(name)

    def _save(self, path: str, target: Path) -> None:
        download = self._download(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f".{target.name}.{uuid.uuid4().hex}.part")
        try:
            with part.open("wb") as file:
                download.readinto(file)
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
