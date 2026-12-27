"""Golden test of the merge: a job of 4 tiles (spec §10.5, T-5.10).

The tiles hold a pattern that can be counted by hand:
- A (north-west): High, sure. B (north-east): Low, sure in the west half, unsure in the east.
- Trees grow in the west half of A and in all of B. The rest of A is built-up, C is wetland.
- C (south-west): Burned with unknown severity, from radar. D (south-east): no result.
The polygon covers everything but the outer 100 pixels on each side.
"""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import rasterio
from shapely.geometry import box

from terrascan.grid.tiling import TileId, tile_bounds
from terrascan.pipeline.source import tile_geobox
from terrascan.pipeline.storage import FolderStorage, Storage
from terrascan.worker.merge import MergeSpec, TileFiles, merge_rasters

A, B = TileId(32622, 133, 2072), TileId(32622, 134, 2072)
C, D = TileId(32622, 133, 2071), TileId(32622, 134, 2071)
INSET = 1000.0  # 100 pixels


def write(storage: Storage, tile: TileId, layer: str, value: int, sure: np.ndarray) -> str:
    path = f"tiles/{tile}/x/{layer}.tif"
    data = np.stack([np.full((256, 256), value, np.uint8), sure.astype(np.uint8)])
    storage.write_raster(path, data, tile_geobox(tile, halo_px=0), nodata=0)
    return path


def photo(storage: Storage, tile: TileId, layer: str, value: int) -> str:
    path = f"tiles/{tile}/x/{layer}.tif"
    data = np.stack([np.full((256, 256), value + band, np.uint8) for band in range(3)])
    storage.write_raster(path, data, tile_geobox(tile, halo_px=0), nodata=0)
    return path


def land(storage: Storage, tile: TileId, west: int, east: int) -> str:
    path = f"tiles/{tile}/x/land.tif"
    data = np.full((1, 256, 256), east, np.uint8)
    data[:, :, :178] = west  # 78 of the columns inside the polygon, for A
    storage.write_raster(path, data, tile_geobox(tile, halo_px=0), nodata=0)
    return path


@pytest.fixture
def spec(tmp_path: Path) -> MergeSpec:
    storage = FolderStorage(tmp_path)
    sure = np.full((256, 256), 90)
    half = sure.copy()
    half[:, 128:] = 49
    kinds = {A: (10, 50), B: (10, 10), C: (90, 90)}
    files = []
    for tile, value, source, certainty in ((A, 4, 1, sure), (B, 2, 1, half), (C, 5, 2, sure)):
        optical = value if source == 1 else 0  # C has no clear optical view
        files.append(
            TileFiles(
                tile_id=str(tile),
                severity=write(storage, tile, "severity", optical, certainty),
                radar=write(storage, tile, "radar", 2, sure),
                best=write(storage, tile, "best", value, certainty),
                source=write(storage, tile, "source", source, sure),
                before=photo(storage, tile, "before", 40),
                after=photo(storage, tile, "after", 80),
                land=land(storage, tile, *kinds[tile]),
            )
        )
    minx, miny, _, _ = tile_bounds(C)
    _, _, maxx, maxy = tile_bounds(B)
    area = box(minx + INSET, miny + INSET, maxx - INSET, maxy - INSET)
    return MergeSpec("job-1", 32622, area.wkb, tuple(files), ("s1", "s2"), str(tmp_path))


def test_area_per_class(spec: MergeSpec) -> None:
    out = merge_rasters(spec)
    # Inside the polygon a tile has 156 x 156 pixels of 100 m2. In B, 128 of the 156 columns
    # are sure: the polygon ends 100 pixels before the eastern edge.
    full, sure = 156 * 156 / 1e4, 128 * 156 / 1e4
    assert out.stats == {
        1: (0.0, 0.0),
        2: (pytest.approx(sure), pytest.approx(full - sure)),
        3: (0.0, 0.0),
        4: (pytest.approx(full), 0.0),
        5: (pytest.approx(full), 0.0),
    }


def test_mosaic_and_clip(spec: MergeSpec, tmp_path: Path) -> None:
    out = merge_rasters(spec)
    assert out.paths == {
        name: f"jobs/job-1/{name}.tif"
        for name in ("severity", "radar", "best", "source", "before", "after", "forest")
    }
    with rasterio.open(tmp_path / out.paths["best"]) as file:
        classes = file.read(1)
        assert file.tags(ns="IMAGE_STRUCTURE")["LAYOUT"] == "COG"
        minx, miny, _, _ = tile_bounds(C)
        _, _, maxx, maxy = tile_bounds(B)
        assert tuple(file.bounds) == (minx, miny, maxx, maxy)
    expected = np.zeros((512, 512), np.uint8)
    expected[100:256, 100:256] = 4
    expected[100:256, 256:412] = 2
    expected[256:412, 100:256] = 5
    np.testing.assert_array_equal(classes, expected)


def test_photos_show_the_surroundings_too(spec: MergeSpec, tmp_path: Path) -> None:
    out = merge_rasters(spec)
    with rasterio.open(tmp_path / out.paths["after"]) as file:
        photo = file.read()
    assert photo.shape == (3, 512, 512)
    assert photo[:, 0, 0].tolist() == [80, 81, 82]  # outside the polygon
    assert not photo[:, 256:, 256:].any()  # tile D has no result


def test_a_result_from_before_there_were_photos(spec: MergeSpec) -> None:
    old = replace(spec, tiles=(replace(spec.tiles[0], before=None, after=None), *spec.tiles[1:]))
    assert set(merge_rasters(old).paths) == {"severity", "radar", "best", "source", "forest"}


def test_area_per_kind_of_land(spec: MergeSpec) -> None:
    out = merge_rasters(spec)
    full, sure, half = 156 * 156 / 1e4, 128 * 156 / 1e4, 78 * 156 / 1e4
    assert out.land == {
        (10, 4): (pytest.approx(half), 0.0),
        (50, 4): (pytest.approx(half), 0.0),
        (10, 2): (pytest.approx(sure), pytest.approx(full - sure)),
        (90, 5): (pytest.approx(full), 0.0),
    }


def test_the_forest_layer_has_only_forest(spec: MergeSpec, tmp_path: Path) -> None:
    out = merge_rasters(spec)
    with rasterio.open(tmp_path / out.paths["forest"]) as file:
        classes = file.read(1)
    expected = np.zeros((512, 512), np.uint8)
    expected[100:256, 100:178] = 4
    expected[100:256, 256:412] = 2
    np.testing.assert_array_equal(classes, expected)


def test_a_result_from_before_the_kind_of_land(spec: MergeSpec) -> None:
    old = replace(spec, tiles=(replace(spec.tiles[0], land=None), *spec.tiles[1:]))
    out = merge_rasters(old)
    assert "forest" not in out.paths
    assert out.land == {}
    assert out.stats == merge_rasters(spec).stats


def test_a_layer_of_an_unused_sensor_is_left_out(spec: MergeSpec) -> None:
    out = merge_rasters(
        MergeSpec(spec.job_id, spec.epsg, spec.area_wkb, spec.tiles, ("s1",), spec.storage)
    )
    assert set(out.paths) == {"radar", "best", "source", "forest"}
