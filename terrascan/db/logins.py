"""Create the local database logins of the apps: python -m terrascan.db.logins

The migrations create roles without a login (ADR 0022). This adds one login for the API
and one for the worker, with the names and passwords from their own URLs in .env. It connects as the
admin of TERRASCAN_DATABASE_URL. Azure uses managed identities instead.
"""

from psycopg import Connection as PsycopgConnection
from psycopg import sql
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, Engine

from terrascan.db.engine import create_db_engine, parse_url


def create_login(admin: Engine, url: URL, role: str) -> None:
    """Create the login in the URL as a member of the role, or update its password."""
    if not url.username or not url.password:
        raise ValueError("the URL needs a user name and a password")
    name = sql.Identifier(url.username)
    with admin.begin() as connection:
        driver = connection.connection.driver_connection
        assert isinstance(driver, PsycopgConnection)  # noqa: S101 - narrows the type
        found = driver.execute(
            "SELECT rolsuper OR NOT rolcanlogin FROM pg_roles WHERE rolname = %s", [url.username]
        ).fetchone()
        if found and found[0]:
            raise ValueError(f"{url.username} is an admin or a group role, choose another login")
        if not found:
            driver.execute(sql.SQL("CREATE ROLE {} LOGIN").format(name))
        # Hashed here, so the password itself is never sent and cannot end up in a server log.
        hashed = driver.pgconn.encrypt_password(
            url.password.encode(), url.username.encode(), b"scram-sha-256"
        ).decode()
        driver.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(name, sql.Literal(hashed)))
        driver.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), name))


class LoginSettings(BaseSettings):
    """The URLs of both apps, without their other settings."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    api: SecretStr = Field(validation_alias="TERRASCAN_API_DATABASE_URL")
    worker: SecretStr = Field(validation_alias="TERRASCAN_WORKER_DATABASE_URL")


def main() -> None:
    settings = LoginSettings()  # type: ignore[call-arg]  # filled from the environment
    admin = create_db_engine()
    try:
        for secret, role in (
            (settings.api, "terrascan_api"),
            (settings.worker, "terrascan_worker"),
        ):
            url = parse_url(secret)
            create_login(admin, url, role)
            print(f"login {url.username} is ready")
    finally:
        admin.dispose()


if __name__ == "__main__":
    main()
