"""Create the database logins of the apps: python -m terrascan.db.logins

The migrations create roles without a login (ADR 0022). This adds one login for the API
and one for the worker, with the names and passwords from their own URLs in .env. It connects as the
admin of TERRASCAN_DATABASE_URL.

In Azure the URLs have no password (ADR 0035). There the names are those of the managed
identities, and the admin is you or an identity that is a Microsoft Entra admin of the server.
"""

from typing import Any

from psycopg import Connection as PsycopgConnection
from psycopg import sql
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, Engine

from terrascan.db.engine import create_db_engine, database_url, in_azure, parse_url


def _exists(driver: PsycopgConnection[Any], name: str) -> bool:
    found = driver.execute(
        "SELECT rolsuper OR rolcreaterole OR NOT rolcanlogin FROM pg_roles WHERE rolname = %s",
        [name],
    ).fetchone()
    if found and found[0]:
        raise ValueError(f"{name} is an admin or a group role, choose another login")
    return found is not None


def _join(driver: PsycopgConnection[Any], role: str, name: str) -> None:
    driver.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), sql.Identifier(name)))


def create_identity_login(driver: PsycopgConnection[Any], name: str, role: str) -> None:
    """Let a managed identity log in, as a member of the role.

    Azure has the function only in the database "postgres", and only for an Entra admin.
    """
    if not _exists(driver, name):
        driver.execute("SELECT * FROM pgaadauth_create_principal(%s, false, false)", [name])
    _join(driver, role, name)


def create_login(admin: Engine, url: URL, role: str) -> None:
    """Create the login in the URL as a member of the role, or update its password."""
    if not url.username or not url.password:
        raise ValueError("the URL needs a user name and a password")
    name = sql.Identifier(url.username)
    with admin.begin() as connection:
        driver = connection.connection.driver_connection
        assert isinstance(driver, PsycopgConnection)  # noqa: S101 - narrows the type
        if not _exists(driver, url.username):
            driver.execute(sql.SQL("CREATE ROLE {} LOGIN").format(name))
        # Hashed here, so the password itself is never sent and cannot end up in a server log.
        hashed = driver.pgconn.encrypt_password(
            url.password.encode(), url.username.encode(), b"scram-sha-256"
        ).decode()
        driver.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(name, sql.Literal(hashed)))
        _join(driver, role, url.username)


class LoginSettings(BaseSettings):
    """The URLs of both apps, without their other settings."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    api: SecretStr = Field(validation_alias="TERRASCAN_API_DATABASE_URL")
    worker: SecretStr = Field(validation_alias="TERRASCAN_WORKER_DATABASE_URL")


def main() -> None:
    settings = LoginSettings()  # type: ignore[call-arg]  # filled from the environment
    server = database_url()
    azure = in_azure(server)
    admin = create_db_engine(server.set(database="postgres") if azure else server)
    try:
        for secret, role in (
            (settings.api, "terrascan_api"),
            (settings.worker, "terrascan_worker"),
        ):
            url = parse_url(secret)
            if azure:
                if not url.username or url.password or url.host != server.host:
                    raise ValueError("the URL of an app needs this server, a name and no password")
                with admin.begin() as connection:
                    driver = connection.connection.driver_connection
                    assert isinstance(driver, PsycopgConnection)  # noqa: S101 - narrows the type
                    create_identity_login(driver, url.username, role)
            else:
                create_login(admin, url, role)
            print(f"login {url.username} is ready")
    finally:
        admin.dispose()


if __name__ == "__main__":
    main()
