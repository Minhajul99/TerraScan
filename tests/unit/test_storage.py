"""Files of the pipeline (spec §10.6)."""

import uuid
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import rasterio

from terrascan.grid.tiling import TileId, tile_bounds
from terrascan.pipeline.source import tile_geobox
from terrascan.pipeline.storage import FolderStorage, composite_path, job_path, tile_path
from terrascan.pipeline.windows import Window

TILE = TileId.parse("32622-0128-2084")
WINDOW = Window(date(2025, 6, 19), date(2025, 8, 2))


def test_paths_follow_the_layout() -> None:
    start = "composites/32622-0128-2084"
    dates = "2025-06-19_2025-08-02"
    assert composite_path(TILE, "s2", WINDOW, None, "0.2.0") == (
        f"{start}/s2/{dates}/0.2.0/composite.tif"
    )
    assert composite_path(TILE, "s1", WINDOW, 105, "0.2.0") == (
        f"{start}/s1/{dates}/105/0.2.0/composite.tif"
    )
    assert composite_path(TILE, "s1", WINDOW, None, "0.2.0") == (
        f"{start}/s1/{dates}/mixed/0.2.0/composite.tif"
    )
    assert tile_path(TILE, "abc", "best") == "tiles/32622-0128-2084/abc/best.tif"
    assert job_path("j", "radar") == "jobs/j/radar.tif"


@pytest.mark.parametrize(
    "bad", ["../x.tif", "a/../../x.tif", "/etc/passwd", "C:/x.tif", "a\\b", ""]
)
def test_paths_cannot_leave_the_folder(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError, match="path"):
        FolderStorage(tmp_path).fetch(bad, "")


def test_a_raster_is_a_cog_with_the_grid_of_the_tile(tmp_path: Path) -> None:
    storage = FolderStorage(tmp_path)
    data = np.arange(2 * 320 * 320, dtype=np.uint16).reshape(2, 320, 320)
    storage.write_raster("a/b.tif", data, tile_geobox(TILE), nodata=0)
    read = storage.read_raster("a/b.tif")
    np.testing.assert_array_equal(read, data)
    with rasterio.open(tmp_path / "a/b.tif") as file:
        assert file.tags(ns="IMAGE_STRUCTURE")["LAYOUT"] == "COG"
        assert file.compression.name == "deflate"
        assert file.crs.to_epsg() == 32622
        minx, miny, maxx, maxy = tile_bounds(TILE)
        assert tuple(file.bounds) == (minx - 320, miny - 320, maxx + 320, maxy + 320)
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["b.tif"]  # no temporary file left


def test_only_the_files_of_one_job_are_removed(tmp_path: Path) -> None:
    storage = FolderStorage(tmp_path)
    job, other = uuid.uuid4(), uuid.uuid4()
    for one in (job, other):
        with storage.writing(job_path(str(one), "best")) as file:
            file.write_bytes(b"x")
    storage.remove_job(job)
    assert [folder.name for folder in (tmp_path / "jobs").iterdir()] == [str(other)]
    storage.remove_job(job)  # nothing there any more
