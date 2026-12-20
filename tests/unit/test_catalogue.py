"""Fire catalogue rules (ADR 0016). No network and no database."""

from datetime import date
from typing import Any

import geopandas as gpd
import httpx
import pandas as pd
import pytest
from shapely.geometry import GeometryCollection, LineString, Point, Polygon, box

from terrascan.labels import catalogue as cat

NO_DATES: dict[str, Any] = dict.fromkeys(
    ["cnfdb_start", "cnfdb_out", "hotspot_start", "hotspot_end", "agency_start", "agency_end"]
)


def dates(**given: date) -> cat.FireDates:
    return cat.choose_dates(2025, **{**NO_DATES, **given})


def test_kingston_starts_in_august_not_with_the_may_fire() -> None:
    got = dates(
        cnfdb_start=date(2025, 8, 3),
        hotspot_start=date(2025, 5, 7),
        hotspot_end=date(2025, 8, 25),
        agency_start=date(2025, 5, 13),
    )
    assert got == cat.FireDates(date(2025, 8, 3), "cnfdb", date(2025, 8, 25), "hotspot", True)


def test_without_cnfdb_the_earliest_nbac_date_is_the_start() -> None:
    got = dates(hotspot_start=date(2025, 7, 20), agency_start=date(2025, 7, 19))
    assert (got.start, got.start_source, got.disagree) == (date(2025, 7, 19), "nbac", False)


def test_end_uses_the_last_hotspot_then_the_agency_then_cnfdb() -> None:
    hotspot, agency, out = date(2025, 7, 10), date(2025, 8, 1), date(2025, 9, 1)
    assert dates(hotspot_end=hotspot, agency_end=agency, cnfdb_out=out).end == hotspot
    assert dates(agency_end=agency, cnfdb_out=out).end == agency
    assert dates(cnfdb_out=out).end == out


def test_dates_outside_the_fire_year_are_ignored() -> None:
    got = dates(cnfdb_start=date(2019, 7, 1), agency_end=date(2031, 1, 1))
    assert got == cat.FireDates(None, None, None, None, False)


def test_an_end_before_the_start_is_skipped() -> None:
    got = dates(
        cnfdb_start=date(2025, 8, 3), hotspot_end=date(2025, 5, 9), agency_end=date(2025, 8, 9)
    )
    assert (got.end, got.end_source) == (date(2025, 8, 9), "agency")


@pytest.mark.parametrize(("day", "expected"), [(15, False), (16, True)])
def test_disagree_needs_more_than_14_days(day: int, expected: bool) -> None:
    got = dates(cnfdb_start=date(2025, 7, day), hotspot_start=date(2025, 7, 1))
    assert got.disagree is expected


def test_parse_dates_handles_both_formats_and_rubbish() -> None:
    got = cat.parse_dates(pd.Series(["2025-08-03Z", "2025-08-03", None, "soon"]))
    assert got.tolist() == [date(2025, 8, 3), date(2025, 8, 3), None, None]


def test_polygons_only_repairs_a_bow_tie_and_drops_lines() -> None:
    bow_tie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
    assert cat.polygons_only(bow_tie).is_valid
    mixed = GeometryCollection([box(0, 0, 1, 1), LineString([(5, 5), (6, 6)])])
    assert cat.polygons_only(mixed).equals(box(0, 0, 1, 1))


def nbac(*rows: dict[str, Any]) -> gpd.GeoDataFrame:
    base: dict[str, Any] = {
        "year": 2025,
        "poly_ha": 400.0,
        "hs_sdate": None,
        "hs_edate": None,
        "ag_sdate": None,
        "ag_edate": None,
        "prescribed": None,
        "version": "v1",
        "geometry": box(0, 0, 2000, 2000),
    }
    return gpd.GeoDataFrame([base | r for r in rows], geometry="geometry", crs=3978)


def cnfdb(*rows: dict[str, Any]) -> gpd.GeoDataFrame:
    base: dict[str, Any] = {
        "year": 2025,
        "size_ha": 400.0,
        "rep_date": date(2025, 7, 1),
        "out_date": None,
        "firename": None,
        "prescribed": None,
        "geometry": Point(1000, 1000),
    }
    return gpd.GeoDataFrame([base | r for r in rows], geometry="geometry", crs=3978)


ECOZONES = gpd.GeoDataFrame(
    {"ecozone": ["West", "East"]},
    geometry=[box(-1e5, -1e5, 5000, 1e5), box(5000, -1e5, 1e5, 1e5)],
    crs=3978,
)


def test_parts_of_one_fire_are_merged() -> None:
    merged = cat.merge_parts(
        nbac(
            {"gid": "a", "poly_ha": 100.0, "hs_sdate": date(2025, 7, 5)},
            {
                "gid": "a",
                "poly_ha": 300.0,
                "hs_sdate": date(2025, 7, 2),
                "prescribed": "true",
                "geometry": box(2000, 0, 4000, 2000),
            },
        )
    )
    assert len(merged) == 1
    fire = merged.iloc[0]
    assert (fire["area_ha"], fire["hs_sdate"]) == (400.0, date(2025, 7, 2))
    assert fire["prescribed"]
    assert fire.geometry.area == 4000 * 2000


def matched(fires: gpd.GeoDataFrame, points: gpd.GeoDataFrame) -> dict[int, int]:
    merged = cat.merge_parts(fires)
    return cat.best_matches(cat.near_pairs(merged, points), merged, points)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, {0: 0}),
        ({"geometry": Point(2900, 1000)}, {0: 0}),
        ({"geometry": Point(3100, 1000)}, {}),
        ({"year": 2024}, {}),
        ({"size_ha": 800.0}, {0: 0}),
        ({"size_ha": 810.0}, {}),
    ],
)
def test_match_needs_place_year_and_size(change: dict[str, Any], expected: dict[int, int]) -> None:
    assert matched(nbac({"gid": "a"}), cnfdb({"nfdbfireid": "x", **change})) == expected


def test_each_point_is_used_once_and_the_closest_size_wins() -> None:
    fires = nbac({"gid": "a", "poly_ha": 300.0}, {"gid": "b", "poly_ha": 390.0})
    assert matched(fires, cnfdb({"nfdbfireid": "x"})) == {1: 0}


def test_build_catalogue() -> None:
    fires = nbac({"gid": "a", "hs_edate": date(2025, 7, 9)})
    points = cnfdb(
        {"nfdbfireid": "same", "firename": "Kingston "},
        {"nfdbfireid": "near-but-other-size", "size_ha": 5000.0},
        {"nfdbfireid": "alone", "geometry": Point(9000, 0, 0), "prescribed": "PB"},
    )
    got = cat.build_catalogue(fires, points, ECOZONES).set_index("source_id")
    assert list(got.index) == ["a", "alone"]
    assert got.crs.to_epsg() == 4326
    a, alone = got.loc["a"], got.loc["alone"]
    assert list(a[["source", "name", "cnfdb_id", "ecozone"]]) == [
        "nbac",
        "Kingston",
        "same",
        "West",
    ]
    assert (a["start_date"], a["end_date"]) == (date(2025, 7, 1), date(2025, 7, 9))
    assert (alone["source"], alone["ecozone"]) == ("cnfdb", "East")
    assert alone["prescribed"]
    assert alone.geometry.geom_type == "Point"
    assert not alone.geometry.has_z


def test_a_point_off_the_coast_gets_the_nearest_ecozone() -> None:
    assert cat.ecozone_of([Point(2e5, 0)], ECOZONES) == ["East"]


def test_an_incomplete_answer_is_an_error() -> None:
    body = {"features": [{"type": "Feature"}], "numberMatched": 2}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    with httpx.Client(transport=transport) as client, pytest.raises(RuntimeError, match="1 of 2"):
        cat.fetch_layer(client, "public:nbac", "year=2025")
