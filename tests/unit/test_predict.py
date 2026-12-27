"""From composites to the layers of one tile (spec §7.5, §10.4)."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from terrascan.grid.tiling import TileId
from terrascan.pipeline.s1 import S1Stack
from terrascan.pipeline.s2 import BANDS, S2Composite, S2Stack
from terrascan.pipeline.source import S1Pass
from terrascan.pipeline.storage import FolderStorage
from terrascan.pipeline.windows import Window
from terrascan.worker import tile as tile_module
from terrascan.worker.tile import (
    CachedComposite,
    ModelRef,
    TileSpec,
    best_available,
    process_tile,
    result_hash,
    true_colour,
)

TILE = "32622-0133-2071"
PRE = Window(date(2025, 6, 19), date(2025, 8, 2))
POST = Window(date(2025, 8, 20), date(2025, 9, 19))
LATER = date(2025, 12, 1)
SIZE = 320


def test_best_available_layer() -> None:
    severity = np.array([[3, 0, 0, 0]], np.uint8)  # 0: no view, or smoke
    radar = np.array([[1, 2, 1, 0]], np.uint8)
    best, source = best_available(severity, radar)
    assert best.tolist() == [[3, 5, 1, 0]]
    assert source.tolist() == [[1, 2, 2, 0]]


def test_true_colour_is_the_same_scale_for_every_image() -> None:
    bands = {b: np.array([[0, 500, 3000, 9000, 700]], np.uint16) for b in BANDS}
    bands["B02"] = np.array([[0, 250, 3000, 9000, 700]], np.uint16)
    views = np.array([[1, 1, 1, 1, 0]], np.uint16)
    view = S2Composite(bands, views, np.zeros((1, 5), np.bool_), None)
    red, green, blue = true_colour(view)[:, 0]
    assert red.tolist() == green.tolist()
    assert (red[0], red[3], red[4]) == (1, 255, 0)  # black, white, and no image at all
    assert red[0] < red[1] < red[2] <= red[3]
    assert blue[1] < red[1]


class FakeSource:
    """Scenes with known values. Counts what is loaded."""

    def __init__(self, clear: bool = True, orbits: tuple[tuple[int, ...], ...] = ((105,), (105,))):
        self.clear = clear
        self.orbits = dict(zip((PRE, POST), orbits, strict=True))
        self.loaded: list[tuple[str, Window, int | None]] = []

    def load_s2(self, geobox: Any, start: date, end: date) -> S2Stack:
        window = Window(start, end)
        self.loaded.append(("s2", window, None))
        clear = self.clear or window != PRE
        shape = (1, SIZE, SIZE)
        bands = {b: np.full(shape, 1500, np.uint16) for b in BANDS}
        bands["B02"] = np.full(shape, 1300, np.uint16)
        scl = np.full(shape, 4 if clear else 9, np.uint8)
        if window == POST:
            bands["B02"][:, :, :100] = 4000  # smoke in the west
        when = datetime(end.year, end.month, end.day, tzinfo=UTC)
        return S2Stack(bands, scl, np.array([1000], np.uint16), (when,))

    def s1_passes(self, geobox: Any, start: date, end: date) -> list[S1Pass]:
        when = datetime(end.year, end.month, end.day, tzinfo=UTC)
        return [S1Pass(o, when, 1.0) for o in self.orbits[Window(start, end)]]

    def load_s1(self, geobox: Any, start: date, end: date, orbit: int | None = None) -> S1Stack:
        window = Window(start, end)
        self.loaded.append(("s1", window, orbit))
        orbits = tuple(o for o in self.orbits[window] if orbit in (None, o))
        shape = (len(orbits), SIZE, SIZE)
        when = datetime(end.year, end.month, end.day, tzinfo=UTC)
        bands = {p: np.full(shape, 0.1, np.float32) for p in ("vv", "vh")}
        return S1Stack(bands, orbits, (when,) * len(orbits))

    def load_worldcover(self, geobox: Any) -> np.ndarray:
        classes = np.full((SIZE, SIZE), 10, np.uint8)
        classes[:100] = 80  # water in the north
        return classes


class FakeModel:
    """Always the same class, 90% sure in the top half and 40% in the bottom half."""

    def __init__(self, value: int) -> None:
        self.value = value

    def predict(self, inputs: np.ndarray, usable: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        assert inputs.shape[1:] == (SIZE, SIZE)
        assert np.isfinite(inputs).all()
        classes = np.where(usable, self.value, 0).astype(np.uint8)
        sure = np.full(usable.shape, 0.9, np.float32)
        sure[128:] = 0.4
        return classes, sure


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    models = {"sev-1": FakeModel(3), "sar-1": FakeModel(2)}
    monkeypatch.setattr(tile_module, "load_model", lambda _s, ref, _t: models[ref.version])

    def call(source: FakeSource, **changes: Any) -> Any:
        values: dict[str, Any] = {
            "tile_id": TILE,
            "pre": PRE,
            "post": POST,
            "sensors": ("s1", "s2"),
            "sev": ModelRef("sev-1", "a" * 64),
            "sar": ModelRef("sar-1", "b" * 64),
            "pipeline_version": tile_module.PIPELINE_VERSION,
            "cached": (),
            "storage": str(tmp_path),
            "today": LATER,
        }
        return process_tile(TileSpec(**values | changes), source)

    return call


def test_layers_of_one_tile(run: Any, tmp_path: Path) -> None:
    out = run(FakeSource())
    read = FolderStorage(tmp_path).read_raster
    severity, radar = read(out.severity_path), read(out.radar_path)
    best, source = read(out.best_path), read(out.source_path)
    assert severity.shape == best.shape == (2, 256, 256)
    # The halo is 32 pixels, so 100 pixels of water and smoke become 68.
    assert (best[0, :68] == 0).all()
    assert (severity[0, 68:, :68] == 0).all()  # smoke
    assert (severity[0, 68:, 68:] == 3).all()
    assert (radar[0, 68:] == 2).all()
    assert (best[0, 68:, :68] == 5).all()
    assert (best[0, 68:, 68:] == 3).all()
    assert (source[0, 68:, :68] == 2).all()
    assert (source[0, 68:, 68:] == 1).all()
    assert set(np.unique(best[1, 68:128])) == {90}  # percent
    assert set(np.unique(best[1, 128:])) == {40}
    assert (out.s1_newest, out.s2_newest) == (POST.end, POST.end)
    assert not out.pre_fallback
    assert not out.mixed_geometry


def test_photos_of_one_tile(run: Any, tmp_path: Path) -> None:
    out = run(FakeSource())
    read = FolderStorage(tmp_path).read_raster
    before, after = read(out.before_path), read(out.after_path)
    assert before.shape == after.shape == (3, 256, 256)
    assert before.min() > 0  # water and smoke stay in a photo
    assert (after[2, :, :68] > before[2, :, :68]).all()  # the smoke is blue
    assert run(FakeSource(), sensors=("s1",), sev=None).before_path is None


def test_the_kind_of_land_is_kept(run: Any, tmp_path: Path) -> None:
    source = FakeSource()
    out = run(source)
    land = FolderStorage(tmp_path).read_raster(out.land_path)
    assert land.shape == (1, 256, 256)
    assert (land[0, :68] == 80).all()  # also the water, which the maps leave out
    assert (land[0, 68:] == 10).all()


def test_composites_are_reused(run: Any) -> None:
    first = run(FakeSource())
    assert {(c.sensor, c.window, c.orbit) for c in first.new_composites} == {
        ("s2", PRE, None),
        ("s2", POST, None),
        ("s1", PRE, 105),
        ("s1", POST, 105),
    }
    source = FakeSource()
    again = run(source, cached=first.new_composites)
    assert source.loaded == []
    assert again.new_composites == ()
    assert (again.s1_newest, again.s2_newest) == (POST.end, POST.end)


def test_a_composite_of_another_orbit_is_not_used(run: Any) -> None:
    first = run(FakeSource())
    source = FakeSource(orbits=((32,), (32,)))
    run(source, cached=first.new_composites)
    assert source.loaded == [("s1", PRE, 32), ("s1", POST, 32)]


def test_no_shared_orbit_uses_all_and_says_so(run: Any) -> None:
    out = run(FakeSource(orbits=((32, 105), (7,))))
    assert out.mixed_geometry
    assert {c.orbit for c in out.new_composites if c.sensor == "s1"} == {None}


def test_a_fresh_window_is_not_cached(run: Any) -> None:
    out = run(FakeSource(), today=date(2025, 9, 23))  # 4 days after the post window
    assert {c.window for c in out.new_composites} == {PRE}
    out = run(FakeSource(), today=date(2025, 9, 24))
    assert {c.window for c in out.new_composites} == {PRE, POST}


def test_cloudy_pre_window_falls_back_to_the_previous_year(run: Any) -> None:
    source = FakeSource(clear=False)
    out = run(source, sensors=("s2",), sar=None)
    assert out.pre_fallback
    earlier = Window(date(2024, 6, 19), date(2024, 8, 2))
    assert ("s2", earlier, None) in source.loaded


def test_one_sensor_only(run: Any, tmp_path: Path) -> None:
    out = run(FakeSource(), sensors=("s1",), sev=None)
    assert out.severity_path is None
    assert out.s2_newest is None
    assert set(np.unique(FolderStorage(tmp_path).read_raster(out.best_path)[0])) == {0, 5}


def test_no_images_at_all_is_an_empty_tile(run: Any, tmp_path: Path) -> None:
    out = run(FakeSource(orbits=((), ())), sensors=("s1",), sev=None)
    assert not FolderStorage(tmp_path).read_raster(out.best_path)[0].any()
    assert out.s1_newest is None


def test_a_job_of_another_pipeline_version_is_refused(run: Any) -> None:
    with pytest.raises(RuntimeError, match="pipeline"):
        run(FakeSource(), pipeline_version="0.0.1")


def test_the_hash_depends_on_every_input() -> None:
    spec = TileSpec(TILE, PRE, POST, ("s2",), ModelRef("a", ""), None, "1", (), "x", LATER)
    others = [
        TileSpec(TILE, POST, POST, ("s2",), ModelRef("a", ""), None, "1", (), "x", LATER),
        TileSpec(TILE, PRE, POST, ("s1", "s2"), ModelRef("a", ""), None, "1", (), "x", LATER),
        TileSpec(TILE, PRE, POST, ("s2",), ModelRef("b", ""), None, "1", (), "x", LATER),
        TileSpec(TILE, PRE, POST, ("s2",), ModelRef("a", ""), None, "2", (), "x", LATER),
    ]
    assert len({result_hash(s) for s in [spec, *others]}) == 5
    same = TileSpec(TILE, PRE, POST, ("s2",), ModelRef("a", ""), None, "1", (), "y", PRE.end)
    assert result_hash(same) == result_hash(spec)
    assert TileId.parse(TILE)


def test_cached_composite_is_a_plain_value() -> None:
    a = CachedComposite("s2", PRE, None, "p", 1.0, False, None)
    assert a == CachedComposite("s2", PRE, None, "p", 1.0, False, None)
