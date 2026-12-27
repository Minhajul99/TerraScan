"""Database connection. The URL comes from the environment only (spec §15).

In Azure the URL has no password. Every new connection logs in with a token that lives for
about an hour (ADR 0035). A connection that is open stays open when its token ends.
"""

from typing import Any

import certifi
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.engine import URL, make_url

from terrascan import identity

AZURE_HOST = ".postgres.database.azure.com"
TOKEN_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"  # noqa: S105 - not a secret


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
    url = url or database_url()
    connect_args: dict[str, object] = {"connect_timeout": 10}
    if max_seconds is not None:
        connect_args["options"] = f"-c statement_timeout={int(max_seconds)}s"
    if in_azure(url):
        if url.password:
            raise ValueError("Azure takes no password, remove it from the URL (ADR 0035)")
        # The token must reach nobody but the real server.
        connect_args |= {"sslmode": "verify-full", "sslrootcert": certifi.where()}
    # pre_ping replaces connections that died, for example when the database restarted.
    # Error messages go to the log, so they must not have the values of a query (ADR 0037).
    engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True, hide_parameters=True)
    if in_azure(url):
        event.listen(engine, "do_connect", _add_token)
    return engine


def in_azure(url: URL) -> bool:
    return (url.host or "").endswith(AZURE_HOST)


def _add_token(_dialect: Any, _record: Any, _args: Any, values: dict[str, Any]) -> None:
    # The library keeps the token of an app until shortly before it ends.
    values["password"] = identity.credential().get_token(TOKEN_SCOPE).token


def is_admin(connection: Connection) -> bool:
    """No app may be one (spec §15.7). An admin of Azure is not a superuser."""
    query = text(
        "SELECT bool_or(pg_has_role(current_user, oid, 'MEMBER')) FROM pg_roles "
        "WHERE rolsuper OR rolname = 'azure_pg_admin'"
    )
    return bool(connection.execute(query).scalar_one())
