"""Integration test setup: load settings from .env so no credentials live in code.

Values already set in the environment win over .env (CI sets them directly).
"""

import os
import secrets
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import URL, Connection, Engine, text

from terrascan.db.engine import create_db_engine, database_url
from terrascan.db.logins import create_login

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env_file(ENV_FILE)


@contextmanager
def _throwaway_database() -> Iterator[Engine]:
    """A new database, dropped afterwards. The developer's own data is never touched."""
    name = f"test_{uuid.uuid4().hex}"
    server_url = os.environ["TERRASCAN_DATABASE_URL"]
    with psycopg.connect(server_url, connect_timeout=5, autocommit=True) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        engine = create_db_engine(database_url().set(database=name))
        try:
            yield engine
        finally:
            engine.dispose()
            server.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def _alembic(connection: Connection) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["connection"] = connection
    return config


@pytest.fixture
def empty_db() -> Iterator[Connection]:
    """An empty database of its own, for tests that run migrations."""
    with _throwaway_database() as engine, engine.begin() as connection:
        yield connection


@pytest.fixture
def alembic_config(empty_db: Connection) -> Config:
    """Alembic, bound to the empty database."""
    return _alembic(empty_db)


@pytest.fixture(scope="session")
def migrated() -> Iterator[Engine]:
    """A database with every migration applied. Shared, so do not commit rows to it."""
    with _throwaway_database() as engine:
        with engine.begin() as connection:
            command.upgrade(_alembic(connection), "head")
        yield engine


@pytest.fixture
def db(migrated: Engine) -> Iterator[Connection]:
    """A database with every migration applied. What a test writes is rolled back."""
    with migrated.connect() as connection:
        yield connection
        connection.rollback()


@dataclass(frozen=True)
class Live:
    """A migrated database that tests may commit to, with the logins of both apps."""

    admin: Engine
    api_url: URL
    worker: Engine


@pytest.fixture(scope="session")
def _live() -> Iterator[Live]:
    with _throwaway_database() as admin:
        with admin.begin() as connection:
            command.upgrade(_alembic(connection), "head")
        urls = {}
        for role in ("terrascan_api", "terrascan_worker"):
            urls[role] = admin.url.set(
                username=f"test_{uuid.uuid4().hex}", password=secrets.token_urlsafe(16)
            )
            create_login(admin, urls[role], role)
        worker = create_db_engine(urls["terrascan_worker"])
        try:
            yield Live(admin, urls["terrascan_api"], worker)
        finally:
            worker.dispose()
            with admin.begin() as connection:
                driver = connection.connection.driver_connection
                assert isinstance(driver, psycopg.Connection)
                for url in urls.values():
                    driver.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(url.username)))


@pytest.fixture
def live(_live: Live) -> Live:
    """Empty tables and two active models."""
    with _live.admin.begin() as db:
        db.execute(
            text(
                "TRUNCATE users, model_versions, composites, tile_results, fires, "
                "assets_buildings, assets_roads, removed_jobs CASCADE"
            )
        )
        db.execute(
            text(
                "INSERT INTO model_versions (id, kind, sha256, active) VALUES "
                "('sev-1', 'sev', repeat('a', 64), true), ('sar-1', 'sar', repeat('b', 64), true)"
            )
        )
    return _live
