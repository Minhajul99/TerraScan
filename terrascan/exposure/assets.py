"""Load the buildings and roads of Newfoundland and Labrador (spec §8.1, ADR 0024).

    python -m terrascan.exposure.assets 2026-12-23

The date is that of a Geofabrik extract. Geofabrik keeps the last days, the last months and
1 January of every year. The files go to data/raw/assets/. Running it again, also with
another date, replaces the assets. It connects as the admin, because no app may change them.

Only footprints and road lines are read. Names and addresses stay in the source files.
"""

import argparse
import hashlib
import logging
import zipfile
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path

import geopandas as gpd  # type: ignore[import-untyped]
import httpx
import numpy as np
import psycopg
import shapely
from numpy.typing import NDArray
from sqlalchemy import Engine

from terrascan.labels.catalogue import repair_all

logger = logging.getLogger(__name__)

ASSETS_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "assets"
OSM_URL = "https://download.geofabrik.de/north-america/canada/newfoundland-and-labrador/"
MSFT_URL = (
    "https://minedbuildings.z5.web.core.windows.net/legacy/canadian-buildings-v2/"
    "NewfoundlandAndLabrador.zip"
)
# The repository is archived, so this file does not change any more.
MSFT_SHA256 = "d474fb7f3b57bbb215f13b8750e411cfc3de02f4110f92e6e0d2c013fec2c4ea"

# Spec §8.1, and what is not a usable road yet or is indoors (ADR 0024).
NOT_ROADS = ("footway", "path", "steps", "cycleway", "corridor", "proposed", "construction")
NOT_BUILDINGS = ("no", "proposed")
MAX_OVERLAP = 0.5  # of the smaller footprint
AREA_EPSG = 3347  # Statistics Canada Lambert, metres


def read_osm_buildings(path: Path) -> gpd.GeoDataFrame:
    """source_id and geometry. Ids are w<way> or r<relation>, which OSM counts apart."""
    found = gpd.read_file(
        path,
        layer="multipolygons",
        where="building IS NOT NULL",
        columns=["osm_id", "osm_way_id", "building"],
        engine="pyogrio",
    )
    found = found[~found["building"].isin(NOT_BUILDINGS)]
    way = found["osm_way_id"].notna()
    ids = ("w" + found["osm_way_id"].astype("string")).where(
        way, "r" + found["osm_id"].astype("string")
    )
    return _clean(ids, found.geometry)


def read_osm_roads(path: Path) -> gpd.GeoDataFrame:
    """osm_id, highway and geometry."""
    found = gpd.read_file(
        path,
        layer="lines",
        where="highway IS NOT NULL",
        columns=["osm_id", "highway"],
        engine="pyogrio",
    )
    found = found[~found["highway"].isin(NOT_ROADS)].drop_duplicates("osm_id")
    return found[["osm_id", "highway", "geometry"]].reset_index(drop=True)


def read_msft_buildings(path: Path) -> tuple[gpd.GeoDataFrame, date]:
    """The footprints, and the date of the file. They have no ids, so a hash of the shape is one."""
    with zipfile.ZipFile(path) as archive:
        (member,) = [m for m in archive.infolist() if m.filename.endswith(".geojson")]
    found = gpd.read_file(f"/vsizip/{path.as_posix()}/{member.filename}", engine="pyogrio")
    ids = [hashlib.sha256(shape).hexdigest()[:20] for shape in shapely.to_wkb(found.geometry)]
    return _clean(ids, found.geometry), date(*member.date_time[:3])


def _clean(ids: Iterable[str], shapes: "gpd.GeoSeries") -> gpd.GeoDataFrame:
    frame = gpd.GeoDataFrame(
        {"source_id": list(ids)}, geometry=repair_all(shapes.array), crs="EPSG:4326"
    )
    frame = frame[~frame.geometry.is_empty]
    return frame.drop_duplicates("source_id").reset_index(drop=True)


def not_in_osm(msft: gpd.GeoDataFrame, osm: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """The Microsoft footprints that OSM does not have (spec §8.1).

    A footprint is left out when it shares over half of the smaller of the two shapes.
    """
    ours: NDArray[np.object_] = np.asarray(msft.geometry.to_crs(AREA_EPSG).array)
    theirs: NDArray[np.object_] = np.asarray(osm.geometry.to_crs(AREA_EPSG).array)
    left, right = shapely.STRtree(theirs).query(ours, predicate="intersects")
    shared = shapely.area(shapely.intersection(ours[left], theirs[right]))
    smaller = np.minimum(shapely.area(ours[left]), shapely.area(theirs[right]))
    known = np.unique(left[shared > MAX_OVERLAP * smaller])
    return msft.drop(index=msft.index[known]).reset_index(drop=True)


_REPLACE_BUILDINGS = (
    """INSERT INTO assets_buildings (source, source_id, source_date, geom)
       SELECT source, source_id, source_date, ST_Multi(geom) FROM new_assets
       ON CONFLICT (source, source_id)
       DO UPDATE SET source_date = excluded.source_date, geom = excluded.geom""",
    """DELETE FROM assets_buildings b WHERE NOT EXISTS (
       SELECT FROM new_assets n WHERE n.source = b.source AND n.source_id = b.source_id)""",
)
_REPLACE_ROADS = (
    """INSERT INTO assets_roads (osm_id, highway, source_date, geom)
       SELECT source_id::bigint, source, source_date, geom FROM new_assets
       ON CONFLICT (osm_id) DO UPDATE SET highway = excluded.highway,
           source_date = excluded.source_date, geom = excluded.geom""",
    """DELETE FROM assets_roads r WHERE NOT EXISTS (
       SELECT FROM new_assets n WHERE n.source_id::bigint = r.osm_id)""",
)

Row = tuple[str, str, date, bytes]


def _replace(db: psycopg.Connection, rows: Iterable[Row], statements: tuple[str, str]) -> None:
    """Assets that are still there keep their id. The others are added or deleted."""
    with db.cursor() as cursor:
        cursor.execute(
            "CREATE TEMP TABLE new_assets (source text, source_id text, source_date date, "
            "geom geometry(Geometry, 4326)) ON COMMIT DROP"
        )
        with cursor.copy(
            "COPY new_assets (source, source_id, source_date, geom) FROM STDIN"
        ) as copy:
            for source, source_id, day, shape in rows:
                copy.write_row((source, source_id, day, shape.hex()))
        cursor.execute("CREATE INDEX ON new_assets (source_id)")
        cursor.execute("ANALYZE new_assets")
        for statement in statements:
            cursor.execute(statement)
        cursor.execute("DROP TABLE new_assets")


def _wkb(frame: gpd.GeoDataFrame) -> list[bytes]:
    return list(
        shapely.to_wkb(shapely.set_srid(np.asarray(frame.geometry.array), 4326), include_srid=True)
    )


def store(
    engine: Engine,
    osm: gpd.GeoDataFrame,
    msft: gpd.GeoDataFrame,
    roads: gpd.GeoDataFrame,
    osm_date: date,
    msft_date: date,
) -> None:
    """Replace all assets in one transaction, so a job never sees half of them."""
    buildings = [
        (source, source_id, day, shape)
        for source, frame, day in (("osm", osm, osm_date), ("msft", msft, msft_date))
        for source_id, shape in zip(frame["source_id"], _wkb(frame), strict=True)
    ]
    lines = [
        (highway, str(osm_id), osm_date, shape)
        for highway, osm_id, shape in zip(
            roads["highway"], roads["osm_id"], _wkb(roads), strict=True
        )
    ]
    with engine.begin() as connection:
        driver = connection.connection.driver_connection
        assert isinstance(driver, psycopg.Connection)  # noqa: S101 - our own engine
        _replace(driver, buildings, _REPLACE_BUILDINGS)
        _replace(driver, lines, _REPLACE_ROADS)
        driver.execute("ANALYZE assets_buildings")
        driver.execute("ANALYZE assets_roads")


def _digest(path: Path, kind: str) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, kind).hexdigest()


def _download(client: httpx.Client, url: str, path: Path) -> Path:  # pragma: no cover - network
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        with client.stream("GET", url) as response, part.open("wb") as file:
            response.raise_for_status()
            for block in response.iter_bytes(1 << 20):
                file.write(block)
        part.replace(path)
    return path


def fetch_osm(client: httpx.Client, day: date) -> Path:  # pragma: no cover - network
    name = f"newfoundland-and-labrador-{day:%y%m%d}.osm.pbf"
    path = _download(client, OSM_URL + name, ASSETS_DIR / "osm" / name)
    answer = client.get(f"{OSM_URL}{name}.md5")
    if answer.status_code == 404:
        logger.warning("Geofabrik has no checksum for %s", name)
    elif answer.raise_for_status().text.split()[0] != _digest(path, "md5"):
        raise RuntimeError(f"{name} does not match its checksum. Delete it and try again.")
    return path


def fetch_msft(client: httpx.Client) -> Path:  # pragma: no cover - network
    path = _download(client, MSFT_URL, ASSETS_DIR / "msft" / "NewfoundlandAndLabrador.zip")
    if _digest(path, "sha256") != MSFT_SHA256:
        raise RuntimeError(f"{path.name} is not the expected file")
    return path


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network and database
    from terrascan.db.engine import create_db_engine
    from terrascan.logs import setup_logging

    parser = argparse.ArgumentParser(description="Load NL buildings and roads.")
    parser.add_argument("osm_date", type=date.fromisoformat, help="date of the Geofabrik extract")
    args = parser.parse_args(argv)
    setup_logging()
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        osm_file, msft_file = fetch_osm(client, args.osm_date), fetch_msft(client)
    osm, roads = read_osm_buildings(osm_file), read_osm_roads(osm_file)
    msft, msft_date = read_msft_buildings(msft_file)
    extra = not_in_osm(msft, osm)
    logger.info("OSM %s: %d buildings, %d roads", args.osm_date, len(osm), len(roads))
    logger.info(
        "Microsoft %s: %d buildings, %d of them already in OSM",
        msft_date,
        len(msft),
        len(msft) - len(extra),
    )
    engine = create_db_engine()
    store(engine, osm, extra, roads, args.osm_date, msft_date)
    engine.dispose()
    logger.info("stored %d buildings and %d roads", len(osm) + len(extra), len(roads))


if __name__ == "__main__":  # pragma: no cover
    main()
