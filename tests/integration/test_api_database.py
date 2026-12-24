"""The API's own database login, and /ready with a real database (spec §15.7, ADR 0022)."""

import os
import secrets
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import URL, Engine, text

from terrascan.api.main import create_app
from terrascan.api.settings import ApiSettings
from terrascan.db.engine import create_db_engine
from terrascan.db.logins import create_login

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
