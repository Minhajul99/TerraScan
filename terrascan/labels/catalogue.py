"""Fire catalogue: NBAC burned areas with CNFDB dates and ecozones (spec §6.1, ADR 0016).

Everything is read from public web services, so nothing has to be downloaded first:

    alembic upgrade head
    python -m terrascan.labels.catalogue

Functions that do not start with fetch_ are pure and need no network.
"""

import argparse
import math
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Any

import geopandas as gpd  # type: ignore[import-untyped]
import httpx
import numpy as np
import pandas as pd  # type: ignore[import-untyped]
import shapely
from shapely.geometry.base import BaseGeometry

# Natural Resources Canada fire service: NBAC and CNFDB points (fires of 200 ha and more).
FIRE_WFS_URL = "https://geoserver.cwfif.nrcan.gc.ca/geoserver/wfs"
# Agriculture and Agri-Food Canada: National Ecological Framework, terrestrial ecozones.
ECOZONE_URL = (
    "https://services.arcgis.com/lGOekm0RsNxYnT3j/arcgis/rest/services/"
    "National_ecological_framework_of_Canada_ecozones/FeatureServer/0/query"
)
FIRST_YEAR, LAST_YEAR = 2017, 2025

# Canada Atlas Lambert, the CRS of both fire sources. Distances are in metres.
CANADA_EPSG = 3978

MATCH_DISTANCE_M = 1000.0
MATCH_SIZE_RATIO = 2.0
DISAGREE_DAYS = 14


@dataclass(frozen=True)
class FireDates:
    """Start and end of a fire, and where each one comes from."""

    start: date | None
    start_source: str | None
    end: date | None
    end_source: str | None
    disagree: bool


def choose_dates(
    year: int,
    cnfdb_start: date | None,
    cnfdb_out: date | None,
    hotspot_start: date | None,
    hotspot_end: date | None,
    agency_start: date | None,
    agency_end: date | None,
) -> FireDates:
    """Pick the best start and end date (ADR 0016). Dates outside the fire year are errors.

    disagree is true when CNFDB and NBAC put the start more than DISAGREE_DAYS apart. That
    happens when NBAC merges two fires, or when a date was typed wrongly.
    """

    def usable(value: date | None) -> date | None:
        return value if value is not None and value.year == year else None

    cnfdb = usable(cnfdb_start)
    nbac = min((d for d in (usable(hotspot_start), usable(agency_start)) if d), default=None)
    start = cnfdb or nbac
    start_source = "cnfdb" if cnfdb else "nbac" if nbac else None

    end = end_source = None
    for source, value in (
        ("hotspot", usable(hotspot_end)),
        ("agency", usable(agency_end)),
        ("cnfdb", usable(cnfdb_out)),
    ):
        if value is not None and (start is None or value >= start):
            end, end_source = value, source
            break

    disagree = bool(cnfdb and nbac and abs((cnfdb - nbac).days) > DISAGREE_DAYS)
    return FireDates(start, start_source, end, end_source, disagree)


def parse_dates(values: "pd.Series[Any]") -> "pd.Series[Any]":
    """The service writes dates as 2025-08-03 or 2025-08-03Z. Anything else becomes None."""
    text = values.astype("string").str.slice(0, 10)
    parsed = pd.to_datetime(text, format="%Y-%m-%d", errors="coerce")
    return pd.Series([None if pd.isna(v) else v.date() for v in parsed], values.index, dtype=object)


def polygons_only(geom: BaseGeometry) -> BaseGeometry:
    """Repair a geometry and drop the lines and points that a repair can leave behind."""
    if not geom.is_valid:
        geom = shapely.make_valid(geom)
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    parts = [p for p in shapely.get_parts(geom) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(parts)


def repair_all(geoms: Sequence[BaseGeometry]) -> list[BaseGeometry]:
    """polygons_only for many geometries. The check is slow on NBAC, so it runs in threads."""
    with ThreadPoolExecutor() as pool:
        valid = pool.map(shapely.is_valid, geoms)
        return [g if ok else polygons_only(g) for g, ok in zip(geoms, valid, strict=True)]


def merge_parts(nbac: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """One row per fire. NBAC splits a fire at province and park borders (same gid)."""
    nbac = nbac.set_geometry(repair_all(list(nbac.geometry)), crs=nbac.crs)

    def first_date(values: "pd.Series[Any]") -> date | None:
        return min((v for v in values if v is not None), default=None)

    def last_date(values: "pd.Series[Any]") -> date | None:
        return max((v for v in values if v is not None), default=None)

    rows = []
    for gid, parts in nbac.groupby("gid", sort=True):
        geoms = list(parts.geometry)
        rows.append(
            {
                "gid": gid,
                "year": int(parts["year"].iloc[0]),
                "area_ha": float(parts["poly_ha"].sum()),
                "hs_sdate": first_date(parts["hs_sdate"]),
                "hs_edate": last_date(parts["hs_edate"]),
                "ag_sdate": first_date(parts["ag_sdate"]),
                "ag_edate": last_date(parts["ag_edate"]),
                "prescribed": bool((parts["prescribed"] == "true").any()),
                "version": parts["version"].iloc[0],
                "geometry": geoms[0] if len(geoms) == 1 else shapely.union_all(geoms),
            }
        )
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=nbac.crs)


def near_pairs(nbac: gpd.GeoDataFrame, cnfdb: gpd.GeoDataFrame) -> pd.DataFrame:
    """Row numbers of every NBAC fire and CNFDB point of the same year within 1 km."""
    tree = shapely.STRtree(nbac.geometry.to_numpy())
    points, fires = tree.query(
        cnfdb.geometry.to_numpy(), predicate="dwithin", distance=MATCH_DISTANCE_M
    )
    same_year = nbac["year"].to_numpy()[fires] == cnfdb["year"].to_numpy()[points]
    return pd.DataFrame({"fire": fires[same_year], "point": points[same_year]})


def best_matches(
    pairs: pd.DataFrame, nbac: gpd.GeoDataFrame, cnfdb: gpd.GeoDataFrame
) -> dict[int, int]:
    """NBAC row -> CNFDB row: the closest size, at most 2 times apart, each used once."""
    fires, points = pairs["fire"].to_numpy(), pairs["point"].to_numpy()
    ratio = np.abs(np.log(cnfdb["size_ha"].to_numpy()[points] / nbac["area_ha"].to_numpy()[fires]))
    matches: dict[int, int] = {}
    used: set[int] = set()
    for n in np.lexsort((points, fires, ratio)):
        fire, point = int(fires[n]), int(points[n])
        if ratio[n] > math.log(MATCH_SIZE_RATIO) + 1e-9:
            break
        if fire not in matches and point not in used:
            matches[fire] = point
            used.add(point)
    return matches


def ecozone_of(points: Sequence[BaseGeometry], ecozones: gpd.GeoDataFrame) -> list[str]:
    """Ecozone of each point. Just off the mapped coast, the nearest ecozone counts."""
    tree = shapely.STRtree(ecozones.geometry.to_numpy())
    nearest = tree.nearest(np.array(points, dtype=object))
    return [str(name) for name in ecozones["ecozone"].to_numpy()[nearest]]


def build_catalogue(
    nbac_parts: gpd.GeoDataFrame, cnfdb: gpd.GeoDataFrame, ecozones: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    """Every NBAC fire, plus the CNFDB fires that NBAC does not have (as points).

    All inputs are in EPSG:3978. The result is in lon/lat, one row per fire.
    """
    nbac = merge_parts(nbac_parts)
    pairs = near_pairs(nbac, cnfdb)
    matches = best_matches(pairs, nbac, cnfdb)

    rows: list[dict[str, Any]] = []
    for i, fire in enumerate(nbac.to_dict("records")):
        point = cnfdb.iloc[matches[i]].to_dict() if i in matches else {}
        dates = choose_dates(
            fire["year"],
            point.get("rep_date"),
            point.get("out_date"),
            fire["hs_sdate"],
            fire["hs_edate"],
            fire["ag_sdate"],
            fire["ag_edate"],
        )
        cnfdb_id, name = point.get("nfdbfireid"), point.get("firename")
        rows.append(_row("nbac", fire["gid"], cnfdb_id, name, fire, dates))

    # A point near an NBAC fire of that year is most likely the same fire, even when the
    # sizes are too different for a match. Adding it would list the fire twice.
    alone = cnfdb.drop(cnfdb.index[sorted(set(pairs["point"]))])
    for fire in alone.to_dict("records"):
        dates = choose_dates(
            int(fire["year"]), fire["rep_date"], fire["out_date"], None, None, None, None
        )
        fire |= {
            "area_ha": fire["size_ha"],
            "version": None,
            "prescribed": fire["prescribed"] == "PB",
        }
        cnfdb_id = fire["nfdbfireid"]
        rows.append(_row("cnfdb", cnfdb_id, cnfdb_id, fire["firename"], fire, dates))

    result = gpd.GeoDataFrame(rows, geometry="geometry", crs=f"EPSG:{CANADA_EPSG}")
    # CNFDB points come with a height of 0, which the table does not accept.
    result["geometry"] = shapely.force_2d(result.geometry.to_numpy())
    result["ecozone"] = ecozone_of(list(result.geometry.centroid), ecozones)
    return result.to_crs(4326)


def _row(
    source: str,
    source_id: str,
    cnfdb_id: str | None,
    name: object,
    fire: dict[str, Any],
    dates: FireDates,
) -> dict[str, Any]:
    return {
        "source": source,
        "source_id": source_id,
        "source_version": fire["version"],
        "cnfdb_id": cnfdb_id,
        "name": name.strip() or None if isinstance(name, str) else None,
        "year": int(fire["year"]),
        "start_date": dates.start,
        "start_source": dates.start_source,
        "end_date": dates.end,
        "end_source": dates.end_source,
        "dates_disagree": dates.disagree,
        "area_ha": float(fire["area_ha"]),
        "prescribed": fire["prescribed"],
        "geometry": fire["geometry"],
    }


def _get_json(client: httpx.Client, url: str, params: dict[str, str]) -> dict[str, Any]:
    response = client.get(url, params=params)
    response.raise_for_status()
    body: dict[str, Any] = response.json()
    return body


def fetch_layer(client: httpx.Client, layer: str, cql_filter: str) -> gpd.GeoDataFrame:
    """All features of a fire layer that pass the filter, in EPSG:3978.

    The service rounds coordinates to 4 decimals. That is 10 m in degrees but nothing in
    metres, so the projected CRS is requested.
    """
    body = _get_json(
        client,
        FIRE_WFS_URL,
        {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": layer,
            "outputFormat": "application/json",
            "srsName": f"EPSG:{CANADA_EPSG}",
            "cql_filter": cql_filter,
        },
    )
    features, matched = body["features"], body["numberMatched"]
    if not features or len(features) != matched:
        raise RuntimeError(f"{layer}: got {len(features)} of {matched} features ({cql_filter})")
    return gpd.GeoDataFrame.from_features(features, crs=f"EPSG:{CANADA_EPSG}")


def fetch_nbac(client: httpx.Client, first: int, last: int) -> gpd.GeoDataFrame:
    """NBAC polygons, one request per year."""
    with ThreadPoolExecutor(3) as pool:
        years = pool.map(
            lambda year: fetch_layer(client, "public:nbac", f"year={year:d}"),
            range(first, last + 1),
        )
        data = pd.concat(list(years), ignore_index=True)
    for column in ("hs_sdate", "hs_edate", "ag_sdate", "ag_edate"):
        data[column] = parse_dates(data[column])
    return data


def fetch_cnfdb(client: httpx.Client, first: int, last: int) -> gpd.GeoDataFrame:
    """CNFDB fire points. The service only lists fires of 200 ha and more."""
    data = fetch_layer(client, "public:NFDB_point", f"year BETWEEN {first:d} AND {last:d}")
    for column in ("rep_date", "out_date"):
        data[column] = parse_dates(data[column])
    return data


def fetch_ecozones(client: httpx.Client) -> gpd.GeoDataFrame:
    """Terrestrial ecozones of Canada, in EPSG:3978."""
    body = _get_json(
        client,
        ECOZONE_URL,
        {"where": "1=1", "outFields": "ECOZONE_NAME_EN", "outSR": "4326", "f": "geojson"},
    )
    data = gpd.GeoDataFrame.from_features(body["features"], crs="EPSG:4326")
    data = data.rename(columns={"ECOZONE_NAME_EN": "ecozone"}).to_crs(CANADA_EPSG)
    data["geometry"] = [polygons_only(g) for g in data.geometry]
    return data


def fetch_catalogue(first: int = FIRST_YEAR, last: int = LAST_YEAR) -> gpd.GeoDataFrame:
    """Read all three sources and build the catalogue."""
    transport = httpx.HTTPTransport(retries=3)
    with httpx.Client(transport=transport, timeout=httpx.Timeout(240, connect=20)) as client:
        ecozones = fetch_ecozones(client)
        cnfdb = fetch_cnfdb(client, first, last)
        nbac = fetch_nbac(client, first, last)
    return build_catalogue(nbac, cnfdb, ecozones)


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network and database
    from terrascan.db.engine import create_db_engine
    from terrascan.db.fires import replace_fires

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--first-year", type=int, default=FIRST_YEAR)
    parser.add_argument("--last-year", type=int, default=LAST_YEAR)
    args = parser.parse_args(argv)

    catalogue = fetch_catalogue(args.first_year, args.last_year)
    with create_db_engine().begin() as connection:
        removed = replace_fires(connection, catalogue)
    counts = catalogue["source"].value_counts().to_dict()
    print(f"loaded {len(catalogue)} fires {counts}, removed {removed} old ones")


if __name__ == "__main__":  # pragma: no cover
    main()
