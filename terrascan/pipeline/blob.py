"""The files of the pipeline in Azure Blob Storage (ADR 0035).

Files are downloaded and uploaded whole. They are small, and GDAL cannot log in to Azure with
the identity of a container app.
"""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import rasterio
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import ContainerClient, StorageStreamDownloader
from rasterio.io import MemoryFile

from terrascan import identity
from terrascan.pipeline.storage import Storage, checked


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
    models: Path  # local copies of files that are used again and again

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
        download = self._download(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f".{target.name}.{uuid.uuid4().hex}.part")
        try:
            with part.open("wb") as file:
                download.readinto(file)
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        return target
