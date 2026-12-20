"""The fires table: migration and loading, in a throwaway database."""

import os
import uuid
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import geopandas as gpd
import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from psycopg import sql
from shapely.geometry import Point, box
from sqlalchemy import Connection, inspect, text

from terrascan.db.engine import create_db_engine, database_url
from terrascan.db.fires import replace_fires
from terrascan.db.models import Base

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def empty_db() -> Iterator[Connection]:
    """A new database, dropped afterwards. The developer's own data is never touched."""
    name = f"test_{uuid.uuid4().hex}"
    server_url = os.environ["TERRASCAN_DATABASE_URL"]
    with psycopg.connect(server_url, connect_timeout=5, autocommit=True) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        engine = create_db_engine(database_url().set(database=name))
        try:
            with engine.begin() as connection:
                yield connection
        finally:
            engine.dispose()
            server.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def alembic_config(connection: Connection) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["connection"] = connection
    return config


def fires(*ids: str, name: str | None = None) -> gpd.GeoDataFrame:
    base = {
        "source": "nbac",
        "source_version": "v1",
        "cnfdb_id": None,
        "name": name,
        "year": 2025,
        "start_date": date(2025, 8, 3),
        "start_source": "cnfdb",
        "end_date": None,
        "end_source": None,
        "dates_disagree": False,
        "area_ha": 9541.7,
        "prescribed": False,
        "ecozone": "Boreal Shield",
    }
    shapes = {"point": Point(-53, 48)}
    area = box(-53.2, 47.7, -53.0, 47.9)
    rows = [base | {"source_id": i, "geometry": shapes.get(i, area)} for i in ids]
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)


def test_migration_matches_the_models_and_can_be_undone(empty_db: Connection) -> None:
    command.upgrade(alembic_config(empty_db), "head")

    def only_ours(_obj: object, name: str | None, kind: str, *_: object) -> bool:
        return kind != "table" or name in Base.metadata.tables  # PostGIS has tables too

    context = MigrationContext.configure(empty_db, opts={"include_object": only_ours})
    assert compare_metadata(context, Base.metadata) == []

    command.downgrade(alembic_config(empty_db), "base")
    assert not inspect(empty_db).has_table("fires")


def test_loading_twice_updates_removes_and_keeps_ids(empty_db: Connection) -> None:
    command.upgrade(alembic_config(empty_db), "head")
    assert replace_fires(empty_db, fires("a", "b", "point")) == 0
    query = text("SELECT source_id, id, name, end_date FROM fires ORDER BY source_id")
    before = {row.source_id: row.id for row in empty_db.execute(query)}

    assert replace_fires(empty_db, fires("a", "point", name="Kingston")) == 1
    after = empty_db.execute(query).all()
    assert {row.source_id: row.id for row in after} == {k: before[k] for k in ("a", "point")}
    assert {row.name for row in after} == {"Kingston"}
    assert after[0].end_date is None

    inside = text("SELECT count(*) FROM fires WHERE ST_Contains(geom, ST_Point(-53.1, 47.8, 4326))")
    assert empty_db.execute(inside).scalar_one() == 1


def test_an_empty_catalogue_is_refused(empty_db: Connection) -> None:
    with pytest.raises(ValueError, match="empty catalogue"):
        replace_fires(empty_db, fires("a").iloc[:0])
