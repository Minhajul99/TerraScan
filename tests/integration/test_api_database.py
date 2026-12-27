"""The API's own database login, and /ready with a real database (spec §15.7, ADR 0022)."""

import os
import secrets
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import URL, Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from terrascan.api.main import create_app
from terrascan.api.settings import ApiSettings
from terrascan.db.engine import create_db_engine, is_admin
from terrascan.db.logins import create_identity_login, create_login

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]

API = "terrascan_api"


@pytest.fixture
def api_url(migrated: Engine) -> Iterator[URL]:
    """A login of its own for the migrated test database, dropped afterwards."""
    name = f"test_{uuid.uuid4().hex}"
    url = migrated.url.set(username=name, password=secrets.token_urlsafe(16))
    yield url
    with migrated.begin() as admin:
        driver = admin.connection.driver_connection
        assert isinstance(driver, psycopg.Connection)
        driver.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(name)))


def client_for(url: URL) -> TestClient:
    raw = url.render_as_string(hide_password=False)
    settings = {"ENV": "local", "AUTH_DISABLED": True, "TERRASCAN_API_DATABASE_URL": raw}
    return TestClient(create_app(ApiSettings.model_validate(settings)))


def test_ready_with_the_api_login(migrated: Engine, api_url: URL) -> None:
    create_login(migrated, api_url, API)
    with client_for(api_url) as client:
        response = client.get("/api/v1/ready")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_not_ready_as_an_admin(migrated: Engine) -> None:
    with client_for(migrated.url) as client:
        response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_ready"


def test_ready_again_after_the_connection_was_lost(migrated: Engine, api_url: URL) -> None:
    create_login(migrated, api_url, API)
    with client_for(api_url) as client:
        assert client.get("/api/v1/ready").status_code == 200
        with migrated.begin() as admin:
            query = text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = :u"
            )
            assert admin.execute(query, {"u": api_url.username}).scalars().all() == [True]
        assert client.get("/api/v1/ready").status_code == 200


def test_the_login_has_the_rights_of_its_role_only(migrated: Engine, api_url: URL) -> None:
    create_login(migrated, api_url, API)
    engine = create_db_engine(api_url)
    query = text(
        "SELECT has_table_privilege('jobs', 'INSERT'), has_table_privilege('results', 'INSERT'), "
        "pg_has_role('terrascan_worker', 'MEMBER'), rolsuper OR rolcreaterole OR rolcreatedb "
        "FROM pg_roles WHERE rolname = current_user"
    )
    try:
        with engine.connect() as connection:
            assert connection.execute(query).one() == (True, False, False, False)
    finally:
        engine.dispose()


def test_an_error_does_not_show_the_values(migrated: Engine) -> None:
    """Errors are logged, and a value can be personal (ADR 0037)."""
    with migrated.connect() as connection, pytest.raises(DBAPIError) as caught:
        connection.execute(text("SELECT CAST(:n AS int) / 0"), {"n": 50100})
    assert "50100" not in str(caught.value)


def test_running_it_again_changes_the_password(migrated: Engine, api_url: URL) -> None:
    create_login(migrated, api_url, API)
    new_url = api_url.set(password=secrets.token_urlsafe(16))
    create_login(migrated, new_url, API)
    with client_for(new_url) as client:
        assert client.get("/api/v1/ready").status_code == 200
    with client_for(api_url) as client:
        assert client.get("/api/v1/ready").status_code == 503


def test_admin_and_group_roles_are_refused(migrated: Engine) -> None:
    for name in (migrated.url.username, "terrascan_api", "terrascan_migrate"):
        with pytest.raises(ValueError, match="login"):
            create_login(migrated, migrated.url.set(username=name), API)
    with pytest.raises(ValueError, match="password"):
        create_login(migrated, migrated.url.set(username="someone", password=""), API)


# In Azure (ADR 0035)

# What Azure has in its "postgres" database. It makes a login for an identity.
CREATE_PRINCIPAL = """
CREATE FUNCTION pgaadauth_create_principal(name text, is_admin boolean, is_mfa boolean)
RETURNS text LANGUAGE plpgsql AS $$
BEGIN
    IF is_admin THEN RAISE EXCEPTION 'an app must not be an admin'; END IF;
    EXECUTE format('CREATE ROLE %I LOGIN', name);
    RETURN 'Created role for ' || name;
END $$
"""


def driver_of(connection: Connection) -> psycopg.Connection[Any]:
    driver = connection.connection.driver_connection
    assert isinstance(driver, psycopg.Connection)
    return driver


def test_an_identity_gets_a_login_with_one_role(migrated: Engine) -> None:
    name = f"id-test-{uuid.uuid4().hex}"
    with migrated.connect() as connection:  # never committed
        connection.execute(text(CREATE_PRINCIPAL))
        for _ in range(2):  # running it again changes nothing
            create_identity_login(driver_of(connection), name, API)
        found = connection.execute(
            text(
                "SELECT rolcanlogin, rolsuper OR rolcreaterole, "
                "pg_has_role(rolname, 'terrascan_api', 'MEMBER'), "
                "pg_has_role(rolname, 'terrascan_worker', 'MEMBER') "
                "FROM pg_roles WHERE rolname = :name"
            ),
            {"name": name},
        ).one()
        connection.rollback()
    assert found == (True, False, True, False)


def test_an_admin_identity_is_refused(migrated: Engine) -> None:
    name = f"id-test-{uuid.uuid4().hex}"
    with migrated.connect() as connection:
        driver = driver_of(connection)
        driver.execute(sql.SQL("CREATE ROLE {} LOGIN CREATEROLE").format(sql.Identifier(name)))
        with pytest.raises(ValueError, match="admin"):
            create_identity_login(driver, name, API)
        connection.rollback()


def test_an_admin_of_azure_counts_as_an_admin(migrated: Engine) -> None:
    """There, the admin is not a superuser."""
    name = sql.Identifier(f"id-test-{uuid.uuid4().hex}")
    with migrated.connect() as connection:
        assert is_admin(connection)
        driver = driver_of(connection)
        driver.execute(sql.SQL("CREATE ROLE {}").format(name))
        driver.execute(sql.SQL("SET LOCAL ROLE {}").format(name))
        assert not is_admin(connection)
        driver.execute("RESET ROLE")
        driver.execute("CREATE ROLE azure_pg_admin")
        driver.execute(sql.SQL("GRANT azure_pg_admin TO {}").format(name))
        driver.execute(sql.SQL("SET LOCAL ROLE {}").format(name))
        assert is_admin(connection)
        connection.rollback()
