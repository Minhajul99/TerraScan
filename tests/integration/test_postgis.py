"""Local PostGIS from docker-compose.yml is up and usable (T-0.3).

Start it first:  docker compose up -d
"""

import os
from collections.abc import Iterator

import psycopg
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]


@pytest.fixture
def conn() -> Iterator[psycopg.Connection]:
    url = os.environ["TERRASCAN_DATABASE_URL"]
    with psycopg.connect(url, connect_timeout=5) as connection:
        yield connection


def test_postgis_version(conn: psycopg.Connection) -> None:
    row = conn.execute("SELECT postgis_version()").fetchone()
    assert row is not None
    assert row[0].startswith("3.4")


def test_postgres_major_version(conn: psycopg.Connection) -> None:
    row = conn.execute("SHOW server_version_num").fetchone()
    assert row is not None
    assert int(row[0]) // 10000 == 16


def test_spatial_query_works(conn: psycopg.Connection) -> None:
    # Geodesic area of a 0.01 x 0.01 degree box near Kingston, NL: about 0.86 km2.
    row = conn.execute(
        "SELECT ST_Area(ST_MakeEnvelope(-53.40, 47.70, -53.39, 47.71, 4326)::geography) / 1e6"
    ).fetchone()
    assert row is not None
    assert 0.7 < row[0] < 1.0
