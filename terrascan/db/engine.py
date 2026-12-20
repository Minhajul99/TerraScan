"""Database connection. The URL comes from the environment only (spec §15)."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url


class DatabaseSettings(BaseSettings):
    """TERRASCAN_DATABASE_URL, from the environment or the local .env file."""

    model_config = SettingsConfigDict(env_prefix="TERRASCAN_", env_file=".env", extra="ignore")

    # SecretStr keeps the password out of logs and error messages.
    database_url: SecretStr


def database_url() -> URL:
    settings = DatabaseSettings()  # type: ignore[call-arg]  # filled from the environment
    return make_url(settings.database_url.get_secret_value()).set(drivername="postgresql+psycopg")


def create_db_engine(url: URL | None = None) -> Engine:
    return create_engine(url or database_url(), connect_args={"connect_timeout": 10})
