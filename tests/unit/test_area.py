"""Polygon validation: every error code of spec §10.1."""

import pytest
from pydantic import ValidationError
from shapely.geometry import MultiPolygon, Polygon, box, mapping

from terrascan.api.area import AreaGeometry, CheckedArea, check_area
from terrascan.api.errors import ApiError


def geojson(shape: Polygon | MultiPolygon) -> AreaGeometry:
    return AreaGeometry.model_validate(mapping(shape))


def code_of(geometry: AreaGeometry) -> str:
    with pytest.raises(ApiError) as caught:
        check_area(geometry)
    assert caught.value.status == 422
    return caught.value.error.code


def test_a_good_polygon_becomes_a_multipolygon_with_tiles() -> None:
    result = check_area(geojson(box(-53.2, 47.75, -53.1, 47.85)))
    assert isinstance(result, CheckedArea)
    assert result.geom.geom_type == "MultiPolygon"
    assert 80 < result.area_km2 < 85  # 7.5 km x 11.1 km
    assert result.epsg == 32622
    assert 15 < len(result.tiles) < 35


def test_a_third_coordinate_is_dropped() -> None:
    ring = [[-53.2, 47.7, 5.0], [-53.1, 47.7, 5.0], [-53.1, 47.8, 5.0], [-53.2, 47.7, 5.0]]
    geometry = AreaGeometry.model_validate({"type": "Polygon", "coordinates": [ring]})
    assert not check_area(geometry).geom.has_z


@pytest.mark.parametrize(
    "rings",
    [
        [[[-53.2, 47.7], [-53.1, 47.8], [-53.1, 47.7], [-53.2, 47.8], [-53.2, 47.7]]],  # bow tie
        [[[-53.2, 47.7], [-53.1, 47.7], [-53.0, 47.7], [-53.2, 47.7]]],  # a line, no area
        [[[-53.2, 47.7], [-53.1, 47.7]]],  # too few points
        [],
        [[[-253.2, 47.7], [-253.1, 47.7], [-253.1, 47.8], [-253.2, 47.7]]],  # not on Earth
    ],
)
def test_invalid_geometry(rings: list[list[list[float]]]) -> None:
    geometry = AreaGeometry.model_validate({"type": "Polygon", "coordinates": rings})
    assert code_of(geometry) == "invalid_geometry"


def test_too_large() -> None:
    assert code_of(geojson(box(-56.5, 48.5, -56.0, 49.0))) == "too_large"  # about 2000 km2


def test_too_many_tiles_counts_as_too_large() -> None:
    """A long thin polygon can be small and still touch more than 120 tiles."""
    strip = Polygon([(-79, 49), (-73, 49), (-73, 49.001), (-79, 49.001)])
    assert code_of(geojson(strip)) == "too_large"


@pytest.mark.parametrize("lon", [-70.0, 2.0])  # Maine, France
def test_outside_region(lon: float) -> None:
    assert code_of(geojson(box(lon, 45.0, lon + 0.05, 45.05))) == "outside_region"


def test_partly_outside_region() -> None:
    assert code_of(geojson(box(-52.7, 47.5, -52.45, 47.55))) == "outside_region"


def test_too_many_vertices() -> None:
    squares = [box(x, 47.7, x + 5e-5, 47.7001) for x in (-53.2 + i * 1e-4 for i in range(1001))]
    many = MultiPolygon(squares)  # 5 points each
    assert code_of(geojson(many)) == "too_many_vertices"


@pytest.mark.parametrize(
    "body",
    [
        {"type": "Point", "coordinates": [-53, 47]},
        {"type": "Polygon", "coordinates": [[[-53, float("nan")]]]},
        {"type": "Polygon", "coordinates": "x"},
        {"type": "Polygon", "coordinates": [], "crs": "EPSG:3857"},
    ],
)
def test_other_shapes_do_not_parse(body: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        AreaGeometry.model_validate(body)
