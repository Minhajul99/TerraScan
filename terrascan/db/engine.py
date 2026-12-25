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


def parse_url(secret: SecretStr, host: str | None = None) -> URL:
    """The URL for our driver. host replaces the one in the URL: in Compose it is "db"."""
    url = make_url(secret.get_secret_value()).set(drivername="postgresql+psycopg")
    return url.set(host=host) if host else url


def database_url() -> URL:
    settings = DatabaseSettings()  # type: ignore[call-arg]  # filled from the environment
    return parse_url(settings.database_url)


def create_db_engine(url: URL | None = None, max_seconds: int | None = None) -> Engine:
    """max_seconds: the database stops any query that takes longer."""
    connect_args: dict[str, object] = {"connect_timeout": 10}
    if max_seconds is not None:
        connect_args["options"] = f"-c statement_timeout={int(max_seconds)}s"
    # pre_ping replaces connections that died, for example when the database restarted.
    return create_engine(url or database_url(), connect_args=connect_args, pool_pre_ping=True)
