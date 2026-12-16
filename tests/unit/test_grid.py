"""Tile grid (spec §4, ADR 0010).

UTM zone of the polygon centroid, 10 m pixels, 256 px tiles aligned to multiples
of 2560 m, tile ID "{epsg}-{col:04d}-{row:04d}".
"""

import pytest
from shapely.geometry import Polygon, box

from terrascan.grid import (
    MAX_TILES_PER_JOB,
    TILE_SIZE_M,
    TileId,
    TooManyTilesError,
    tile_at,
    tile_bounds,
    tiles_covering,
    tiles_covering_utm,
    utm_epsg,
)

# Kingston 2025 fire area, Conception Bay North, NL (approximate).
KINGSTON_LON, KINGSTON_LAT = -53.40, 47.70


def square_deg(lon: float, lat: float, half: float) -> Polygon:
    """A small lon/lat square centred on (lon, lat)."""
    return box(lon - half, lat - half, lon + half, lat + half)


# --------------------------------------------------------------- constants


def test_tile_is_256_pixels_of_10_m() -> None:
    assert TILE_SIZE_M == 2560
    assert MAX_TILES_PER_JOB == 120


# ---------------------------------------------------------------- utm_epsg


@pytest.mark.parametrize(
    ("lon", "lat", "epsg"),
    [
        (KINGSTON_LON, KINGSTON_LAT, 32622),  # NL island: zone 22
        (-60.4, 53.3, 32620),  # Happy Valley-Goose Bay, Labrador: zone 20
        (-123.1, 49.3, 32610),  # Vancouver: zone 10
        (-114.07, 51.05, 32611),  # Calgary: zone 11
    ],
)
def test_utm_epsg_for_canadian_places(lon: float, lat: float, epsg: int) -> None:
    assert utm_epsg(lon, lat) == epsg


def test_utm_epsg_zone_border_belongs_to_eastern_zone() -> None:
    # Zone 21 is 60W..54W and zone 22 is 54W..48W. 54W itself starts zone 22.
    assert utm_epsg(-54.0, 48.0) == 32622
    assert utm_epsg(-54.000001, 48.0) == 32621


@pytest.mark.parametrize(("lon", "lat"), [(-53.4, -10.0), (-181.0, 50.0), (180.0, 50.0)])
def test_utm_epsg_rejects_out_of_range(lon: float, lat: float) -> None:
    with pytest.raises(ValueError):
        utm_epsg(lon, lat)


# ------------------------------------------------------------------ TileId


def test_tile_id_string_format() -> None:
    assert str(TileId(epsg=32622, col=125, row=2064)) == "32622-0125-2064"


def test_tile_id_parse_round_trip() -> None:
    tile = TileId(epsg=32622, col=125, row=2064)
    assert TileId.parse(str(tile)) == tile


@pytest.mark.parametrize(
    "bad",
    ["", "32622-125-2064", "32622-0125", "4326-0125-2064", "32722-0125-2064", "abc-0125-2064"],
)
def test_tile_id_parse_rejects_bad_strings(bad: str) -> None:
    with pytest.raises(ValueError):
        TileId.parse(bad)


# ------------------------------------------------------- tile_at / bounds


def test_tile_bounds_are_aligned_2560_m_squares() -> None:
    minx, miny, maxx, maxy = tile_bounds(TileId(epsg=32622, col=125, row=2064))
    assert (minx, miny) == (125 * 2560, 2064 * 2560)
    assert (maxx - minx, maxy - miny) == (2560, 2560)


def test_tile_at_then_bounds_contains_the_point() -> None:
    x, y = 320_123.4, 5_284_567.8
    tile = tile_at(32622, x, y)
    minx, miny, maxx, maxy = tile_bounds(tile)
    assert minx <= x < maxx
    assert miny <= y < maxy


def test_tile_at_point_on_tile_edge_belongs_to_that_tile() -> None:
    # Lower-left corner is inside the tile; upper-right edge is the next tile.
    assert tile_at(32622, 2560 * 125, 2560 * 2064) == TileId(32622, 125, 2064)
    assert tile_at(32622, 2560 * 126, 2560 * 2064) == TileId(32622, 126, 2064)


# ------------------------------------------------------ tiles_covering_utm


def test_polygon_inside_one_tile_gives_one_tile() -> None:
    geom = box(2560 * 125 + 100, 2560 * 2064 + 100, 2560 * 125 + 200, 2560 * 2064 + 200)
    assert tiles_covering_utm(geom, 32622) == [TileId(32622, 125, 2064)]


def test_polygon_exactly_on_tile_edges_does_not_pull_in_neighbours() -> None:
    geom = box(*tile_bounds(TileId(32622, 125, 2064)))
    assert tiles_covering_utm(geom, 32622) == [TileId(32622, 125, 2064)]


def test_polygon_crossing_a_corner_gives_four_tiles_in_order() -> None:
    cx, cy = 2560 * 126, 2560 * 2065
    geom = box(cx - 10, cy - 10, cx + 10, cy + 10)
    assert tiles_covering_utm(geom, 32622) == [
        TileId(32622, 125, 2064),
        TileId(32622, 126, 2064),
        TileId(32622, 125, 2065),
        TileId(32622, 126, 2065),
    ]


def test_l_shaped_polygon_skips_tiles_it_does_not_overlap() -> None:
    # 2x2 tiles block minus the top-right tile.
    x0, y0, t = 2560 * 125, 2560 * 2064, 2560
    geom = Polygon(
        [
            (x0, y0),
            (x0 + 2 * t, y0),
            (x0 + 2 * t, y0 + t),
            (x0 + t, y0 + t),
            (x0 + t, y0 + 2 * t),
            (x0, y0 + 2 * t),
        ]
    )
    tiles = tiles_covering_utm(geom, 32622)
    assert TileId(32622, 126, 2065) not in tiles
    assert len(tiles) == 3


def test_too_many_tiles_raises() -> None:
    # 12 x 11 = 132 tiles > 120.
    geom = box(0, 0, 2560 * 12 - 1, 2560 * 11 - 1)
    with pytest.raises(TooManyTilesError):
        tiles_covering_utm(geom, 32622)


def test_exactly_the_cap_is_allowed() -> None:
    # 12 x 10 = 120 tiles.
    geom = box(0, 0, 2560 * 12 - 1, 2560 * 10 - 1)
    assert len(tiles_covering_utm(geom, 32622)) == MAX_TILES_PER_JOB


# ---------------------------------------------------------- tiles_covering


def test_kingston_area_uses_zone_22() -> None:
    cover = tiles_covering(square_deg(KINGSTON_LON, KINGSTON_LAT, 0.02))
    assert cover.epsg == 32622
    assert all(t.epsg == 32622 for t in cover.tiles)


def test_tiles_cover_the_whole_polygon() -> None:
    cover = tiles_covering(square_deg(KINGSTON_LON, KINGSTON_LAT, 0.05))
    union = box(*tile_bounds(cover.tiles[0]))
    for t in cover.tiles[1:]:
        union = union.union(box(*tile_bounds(t)))
    assert union.contains(cover.geom_utm)


def test_polygon_across_zone_border_uses_one_zone_from_centroid() -> None:
    # Straddles 54W; centroid is just east of it, so the whole job uses zone 22.
    geom = box(-54.03, 48.0, -53.95, 48.05)
    cover = tiles_covering(geom)
    assert cover.epsg == 32622
    assert all(t.epsg == 32622 for t in cover.tiles)
    union = box(*tile_bounds(cover.tiles[0]))
    for t in cover.tiles[1:]:
        union = union.union(box(*tile_bounds(t)))
    assert union.contains(cover.geom_utm)


def test_large_area_is_rejected() -> None:
    # About 0.3 deg x 0.45 deg at 47.7N is ~ 33 km x 33 km ~ 1,100 km2: far over the cap.
    with pytest.raises(TooManyTilesError):
        tiles_covering(box(-53.6, 47.55, -53.15, 47.85))
