"""Worker settings, from the environment or the local .env file."""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

from terrascan.db.engine import parse_url
from terrascan.pipeline.storage import CONTAINER_URL


class StorageSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True, frozen=True
    )

    storage_dir: Path = Field(default=Path("data/blob"), validation_alias="TERRASCAN_STORAGE_DIR")
    # A container in Azure Blob Storage, instead of the folder (ADR 0035).
    storage_url: str | None = Field(
        default=None, pattern=f"^{CONTAINER_URL}$", validation_alias="TERRASCAN_STORAGE_URL"
    )

    @property
    def location(self) -> str:
        """What open_storage takes."""
        return self.storage_url or str(self.storage_dir.resolve())


class WorkerSettings(StorageSettings):
    # The worker's own login, a member of terrascan_worker.
    database_url: SecretStr = Field(validation_alias="TERRASCAN_WORKER_DATABASE_URL")
    database_host: str | None = Field(default=None, validation_alias="TERRASCAN_DATABASE_HOST")
    slots: int = Field(default=4, ge=1, le=16, validation_alias="TERRASCAN_WORKER_SLOTS")
    # A tile must end before its lease does, or two workers do the same work.
    tile_timeout_s: float = Field(default=240, le=500, validation_alias="TERRASCAN_TILE_TIMEOUT_S")

    def sqlalchemy_url(self) -> URL:
        return parse_url(self.database_url, self.database_host)
