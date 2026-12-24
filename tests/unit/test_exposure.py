"""Asset files, the dedupe rule and polygons (spec §8.1, §8.2)."""

import json
import zipfile
from datetime import date
from pathlib import Path

import geopandas as gpd  # type: ignore[import-untyped]
import numpy as np
import pytest
import shapely
from affine import Affine
from pyproj import Transformer
from shapely.geometry import box

from terrascan.exposure.assets import (
    not_in_osm,
    read_msft_buildings,
    read_osm_buildings,
    read_osm_roads,
)
from terrascan.exposure.polygons import severity_polygons

OSM = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6">
  <node id="1" lat="47.80" lon="-53.20"/><node id="2" lat="47.80" lon="-53.19"/>
  <node id="3" lat="47.81" lon="-53.19"/><node id="4" lat="47.81" lon="-53.20"/>
  <way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="1"/>
    <tag k="building" v="house"/><tag k="name" v="Private"/><tag k="addr:street" v="Main"/></way>
  <way id="11"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="building" v="no"/></way>
  <way id="12"><nd ref="1"/><nd ref="3"/><tag k="highway" v="residential"/>
    <tag k="name" v="Main"/></way>
  <way id="13"><nd ref="1"/><nd ref="2"/><tag k="highway" v="footway"/></way>
  <way id="14"><nd ref="2"/><nd ref="3"/><tag k="highway" v="proposed"/></way>
  <way id="15"><nd ref="2"/><nd ref="4"/><tag k="waterway" v="river"/></way>
</osm>
"""


@pytest.fixture
def osm_file(tmp_path: Path) -> Path:
    path = tmp_path / "small.osm"
    path.write_text(OSM, encoding="utf-8")
    return path


def test_osm_buildings_have_a_stable_id_and_nothing_personal(osm_file: Path) -> None:
    found = read_osm_buildings(osm_file)
    assert found["source_id"].tolist() == ["w10"]
    assert sorted(found.columns) == ["geometry", "source_id"]


def test_osm_roads_leave_out_paths_and_plans(osm_file: Path) -> None:
    found = read_osm_roads(osm_file)
    assert found["osm_id"].astype(int).tolist() == [12]
    assert found["highway"].tolist() == ["residential"]
    assert sorted(found.columns) == ["geometry", "highway", "osm_id"]


def test_microsoft_file(tmp_path: Path) -> None:
    shape = box(-53.2, 47.8, -53.19, 47.81)
    features = [
        {"type": "Feature", "properties": {}, "geometry": shapely.geometry.mapping(s)}
        for s in (shape, shape, box(-53.1, 47.8, -53.09, 47.81))
    ]
    info = zipfile.ZipInfo("NL.geojson", (2019, 5, 8, 10, 52, 0))
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as archive:
        archive.writestr(info, json.dumps({"type": "FeatureCollection", "features": features}))
    found, day = read_msft_buildings(tmp_path / "a.zip")
    assert day == date(2019, 5, 8)
    assert len(found) == 2  # the double is gone
    again, _ = read_msft_buildings(tmp_path / "a.zip")
    assert found["source_id"].tolist() == again["source_id"].tolist()


def frame(*shapes: shapely.Polygon) -> gpd.GeoDataFrame:
    utm = gpd.GeoSeries(list(shapes), crs="EPSG:32622").to_crs(4326)
    ids = [str(n) for n in range(len(shapes))]
    return gpd.GeoDataFrame({"source_id": ids}, geometry=utm.values, crs="EPSG:4326")


def at(x: float, width: float = 10) -> shapely.Polygon:
    return box(330_000 + x, 5_300_000, 330_000 + x + width, 5_300_010)


def test_microsoft_footprints_that_osm_has_are_left_out() -> None:
    osm = frame(at(0), at(100, 40))
    msft = frame(
        at(4),  # shares 60%
        at(6),  # shares 40%
        at(110),  # all of it is inside a larger OSM building
        at(500),  # alone
    )
    assert not_in_osm(msft, osm)["source_id"].tolist() == ["1", "3"]


TRANSFORM = Affine(10, 0, 330_000, 0, -10, 5_300_000)


def test_polygons_cover_each_burned_class_and_nothing_else() -> None:
    classes = np.zeros((40, 40), np.uint8)
    classes[0:20] = 1
    classes[5:15, 5:15] = 4
    classes[8:10, 8:10] = 1  # a hole
    classes[30, 30], classes[31, 31] = 3, 3  # touch at a corner only
    classes[25:27, 0:4] = 5
    found = severity_polygons(classes, TRANSFORM, 32622)
    assert sorted(c for c, _ in found) == [3, 3, 4, 5]
    to_utm = Transformer.from_crs(4326, 32622, always_xy=True)
    for value, wkb in found:
        shape = shapely.from_wkb(wkb)
        assert shape.is_valid
        utm = shapely.transform(shape, lambda xy: np.column_stack(to_utm.transform(*xy.T)))
        pixels = {3: 1, 4: 96, 5: 8}[value]
        assert utm.area == pytest.approx(pixels * 100, rel=1e-3)


def test_nothing_burned_gives_no_polygons() -> None:
    assert severity_polygons(np.ones((8, 8), np.uint8), TRANSFORM, 32622) == []


def test_random_maps_always_give_valid_polygons() -> None:
    rng = np.random.default_rng(1)
    classes = rng.integers(0, 6, (60, 60)).astype(np.uint8)
    found = severity_polygons(classes, TRANSFORM, 32622)
    assert all(shapely.is_valid(shapely.from_wkb([w for _, w in found])))
