"""Region boundaries (spec §10.1 outside_region, §6.4 NL test fires)."""

import pytest
import shapely
from shapely.geometry import Point, box

from terrascan.grid.region import (
    CANADA_BUFFER_M,
    CANADA_SIMPLIFY_M,
    build_buffered_union,
    build_simplified,
    canada_region,
    nl_region,
    to_wgs84,
)

# (lon, lat), approximate.
KINGSTON_FIRE = (-53.40, 47.70)  # 2025 case study, Conception Bay North
ST_JOHNS = (-52.71, 47.56)
HAPPY_VALLEY_GOOSE_BAY = (-60.42, 53.30)  # Labrador
HALIFAX = (-63.57, 44.65)  # Nova Scotia
FERMONT = (-67.09, 52.79)  # Quebec, near the Labrador border
BANGOR_MAINE = (-68.77, 44.80)  # USA, far from the border
MID_ATLANTIC = (-40.0, 45.0)


# ---------------------------------------------------------------- pure builders


def test_union_dissolves_neighbours_and_grows_by_buffer() -> None:
    a = box(0, 0, 10_000, 10_000)
    b = box(10_000, 0, 20_000, 10_000)
    out = build_buffered_union([a, b], buffer_m=5000, simplify_m=100)
    assert out.geom_type == "Polygon"
    minx, miny, maxx, maxy = out.bounds
    # Simplifying may pull the edge in by up to simplify_m.
    assert minx == pytest.approx(-5000, abs=100)
    assert maxx == pytest.approx(25_000, abs=100)
    assert miny == pytest.approx(-5000, abs=100)
    assert maxy == pytest.approx(15_000, abs=100)


def test_buffered_union_keeps_at_least_buffer_minus_twice_simplify() -> None:
    src = box(0, 0, 10_000, 10_000)
    out = build_buffered_union([src], buffer_m=5000, simplify_m=500)
    assert out.contains(shapely.buffer(src, 5000 - 2 * 500))


def test_twice_simplify_must_be_smaller_than_buffer() -> None:
    with pytest.raises(ValueError):
        build_buffered_union([box(0, 0, 1, 1)], buffer_m=100, simplify_m=50)


def test_build_simplified_is_valid() -> None:
    jagged = shapely.Polygon([(0, 0), (1000, 1), (2000, 0), (2000, 2000), (0, 2000)])
    out = build_simplified(jagged, 50)
    assert out.is_valid
    assert len(out.exterior.coords) < len(jagged.exterior.coords)


def test_build_simplified_drops_small_parts() -> None:
    big = box(0, 0, 2000, 2000)  # 4 km²
    small = box(5000, 0, 5500, 500)  # 0.25 km²
    out = build_simplified(shapely.MultiPolygon([big, small]), 50, min_part_area_m2=1_000_000)
    assert out.contains(Point(1000, 1000))
    assert not out.intersects(small)


def test_to_wgs84_puts_statcan_lambert_point_in_canada() -> None:
    # StatCan Lambert (EPSG:3347) false origin is near (-91.87, 63.39).
    out = to_wgs84(Point(6_200_000, 1_700_000), 3347)
    assert -100 < out.x < -80
    assert 40 < out.y < 70


# ---------------------------------------------------------------- committed files


@pytest.mark.parametrize(
    "lonlat", [KINGSTON_FIRE, ST_JOHNS, HAPPY_VALLEY_GOOSE_BAY, HALIFAX, FERMONT]
)
def test_canada_region_contains_canadian_points(lonlat: tuple[float, float]) -> None:
    assert canada_region().contains(Point(lonlat))


@pytest.mark.parametrize("lonlat", [BANGOR_MAINE, MID_ATLANTIC])
def test_canada_region_excludes_far_points(lonlat: tuple[float, float]) -> None:
    assert not canada_region().contains(Point(lonlat))


@pytest.mark.parametrize("lonlat", [KINGSTON_FIRE, ST_JOHNS, HAPPY_VALLEY_GOOSE_BAY])
def test_nl_region_contains_nl_points(lonlat: tuple[float, float]) -> None:
    assert nl_region().contains(Point(lonlat))


@pytest.mark.parametrize("lonlat", [HALIFAX, FERMONT, BANGOR_MAINE])
def test_nl_region_excludes_other_places(lonlat: tuple[float, float]) -> None:
    assert not nl_region().contains(Point(lonlat))


def test_region_files_are_valid_and_nested() -> None:
    canada, nl = canada_region(), nl_region()
    assert canada.is_valid
    assert nl.is_valid
    assert canada.contains(nl)


def test_constants_match_spec() -> None:
    # Spec §10.1: Canada + 5 km, even after both simplify passes.
    assert CANADA_BUFFER_M - 2 * CANADA_SIMPLIFY_M >= 5000
