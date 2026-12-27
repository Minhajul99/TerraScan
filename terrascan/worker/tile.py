"""Process one tile: composites, both models and the best-available layer (spec §10.3).

process_tile has no database access. It gets the cached composites it may use, and returns
what it made. The worker runs it in a process of its own that can be killed (T-5.19).
"""

import hashlib
import json
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Literal, Protocol

import numpy as np
from numpy.typing import NDArray
from odc.geo.geobox import GeoBox

from terrascan.grid.tiling import TileId
from terrascan.ml.normaliser import Kind, Normaliser
from terrascan.ml.onnx_model import HALO_PX, TILE_PX, OnnxModel
from terrascan.pipeline import s1, s2
from terrascan.pipeline.features import POLARISATIONS, optical_features, radar_features
from terrascan.pipeline.indices import FloatArray
from terrascan.pipeline.source import ImageSource, PlanetaryComputerSource, tile_geobox
from terrascan.pipeline.storage import (
    Storage,
    TileLayer,
    composite_path,
    model_path,
    open_storage,
    tile_path,
)
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import Window, previous_year

logger = logging.getLogger(__name__)

STATS_FILE = Path(__file__).resolve().parents[2] / "config" / "normalisation.json"
FIRST_DAY = date(2017, 4, 1)
SETTLED = timedelta(days=5)  # never cache a window that ended later than this (spec §10.4)
MIN_VIEWS = 1.0  # mean clear views of the pre window, below it last year is tried (spec §5.1)
BURNED_UNKNOWN = 5
RADAR_BURNED = 2
# Ground without labels in training, so the models say nothing useful about it (ADR 0023).
WORLDCOVER_NOT_LAND = (0, 80)
CORE = slice(HALO_PX, HALO_PX + TILE_PX)

Sensor = Literal["s1", "s2"]


@dataclass(frozen=True)
class ModelRef:
    version: str
    sha256: str


@dataclass(frozen=True)
class CachedComposite:
    """A composite in storage, one row of the composites table."""

    sensor: Sensor
    window: Window
    orbit: int | None
    path: str
    obs_count_mean: float | None
    mixed_geometry: bool
    newest: date | None


@dataclass(frozen=True)
class TileSpec:
    """Everything that decides the result of a tile."""

    tile_id: str
    pre: Window
    post: Window
    sensors: tuple[Sensor, ...]
    sev: ModelRef | None
    sar: ModelRef | None
    pipeline_version: str
    cached: tuple[CachedComposite, ...]
    storage: str
    today: date
    threads: int = 2


@dataclass(frozen=True)
class TileOutput:
    severity_path: str | None
    radar_path: str | None
    best_path: str
    source_path: str
    before_path: str | None  # true-colour photos, empty without the optical sensor
    after_path: str | None
    land_path: str
    pre_fallback: bool
    mixed_geometry: bool
    s1_newest: date | None
    s2_newest: date | None
    new_composites: tuple[CachedComposite, ...]
    cached_composites: int  # how many came from the cache
    seconds: float


def result_hash(spec: TileSpec) -> str:
    """Folder name of the tile's files: the same inputs always give the same path."""
    key = [
        spec.tile_id,
        *(str(d) for w in (spec.pre, spec.post) for d in (w.start, w.end)),
        sorted(spec.sensors),
        spec.sev.version if spec.sev else None,
        spec.sar.version if spec.sar else None,
        spec.pipeline_version,
    ]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32]


def best_available(
    severity: NDArray[np.uint8], radar: NDArray[np.uint8]
) -> tuple[NDArray[np.uint8], NDArray[np.uint8]]:
    """Optical where there is one, else radar (spec §7.5). Also the sensor: 1 optical, 2 radar."""
    from_radar = np.where(radar == RADAR_BURNED, BURNED_UNKNOWN, radar)
    best = np.where(severity > 0, severity, from_radar).astype(np.uint8)
    source = np.where(severity > 0, 1, np.where(radar > 0, 2, 0)).astype(np.uint8)
    return best, source


WHITE = 0.3  # reflectance shown as white. Burned and living boreal forest are far darker.
GAMMA = 1.6  # makes the dark tones brighter


def true_colour(view: s2.S2Composite) -> NDArray[np.uint8]:
    """Red, green and blue as a picture, 0 where there is no image.

    The scale is fixed, so the photos before and after a fire can be compared.
    """
    values = np.stack([view.reflectance(b) for b in ("B04", "B03", "B02")])
    shown = 1 + 254 * np.clip(values / WHITE, 0, 1) ** (1 / GAMMA)
    return np.asarray(np.nan_to_num(np.rint(shown), nan=0), np.uint8)


_loading = Lock()  # so that tiles that start together do not all load it


@lru_cache(maxsize=2)
def _checked_model(path: Path, sha256: str, threads: int) -> OnnxModel:
    return OnnxModel(path, sha256, threads)


def load_model(storage: Storage, ref: ModelRef, threads: int) -> OnnxModel:
    """The model from storage, only if its sha256 is the registered one.

    A process loads it once. ONNX Runtime allows several threads to use it.
    """
    with _loading:
        file = storage.fetch(model_path(ref.version), ref.sha256)
        return _checked_model(file, ref.sha256, threads)


def read_optical(storage: Storage, path: str) -> s2.S2Composite:
    """A stored composite: the bands in s2.BANDS order, the view count and the smoke mask."""
    data = storage.read_raster(path)
    bands = dict(zip(s2.BANDS, data, strict=False))
    return s2.S2Composite(bands, data[-2], data[-1].astype(np.bool_), None)


class CompositeSpec(Protocol):
    """What Composites needs to know about a task."""

    @property
    def cached(self) -> tuple[CachedComposite, ...]: ...
    @property
    def pipeline_version(self) -> str: ...
    @property
    def today(self) -> date: ...


@dataclass
class Composites:
    """Composites of one tile, from the cache where possible."""

    spec: CompositeSpec
    source: ImageSource
    storage: Storage
    tile: TileId
    geobox: GeoBox
    made: list[CachedComposite] = field(default_factory=list)
    hits: int = 0

    def _find(self, sensor: Sensor, window: Window, orbit: int | None) -> CachedComposite | None:
        for entry in self.spec.cached:
            if (entry.sensor, entry.window, entry.orbit) == (sensor, window, orbit):
                self.hits += 1
                return entry
        return None

    def _keep(
        self, entry: CachedComposite, data: NDArray[np.generic], nodata: float | None
    ) -> None:
        """Store it, unless new scenes of the window can still appear."""
        if entry.window.end <= self.spec.today - SETTLED:
            self.storage.write_raster(entry.path, data, self.geobox, nodata)
            self.made.append(entry)

    def optical(self, window: Window) -> tuple[s2.S2Composite, CachedComposite]:
        """Bands in s2.BANDS order, then the view count, then the smoke mask."""
        entry = self._find("s2", window, None)
        if entry is not None:
            return read_optical(self.storage, entry.path), entry
        view = s2.composite(self.source.load_s2(self.geobox, window.start, window.end))
        entry = CachedComposite(
            sensor="s2",
            window=window,
            orbit=None,
            path=composite_path(self.tile, "s2", window, None, self.spec.pipeline_version),
            obs_count_mean=float(view.obs_count[CORE, CORE].mean()),
            mixed_geometry=False,
            newest=view.newest.date() if view.newest else None,
        )
        if all(b in view.bands for b in s2.BANDS):  # recovery loads only what it needs
            layers = [view.bands[b] for b in s2.BANDS]
            layers += [view.obs_count, view.smoke_suspect.astype(np.uint16)]
            # No nodata value: 0 is a real reflectance, the view count says where there is data.
            self._keep(entry, np.stack(layers), nodata=None)
        return view, entry

    def radar(self, window: Window, orbit: int | None) -> tuple[FloatArray, CachedComposite]:
        """VV and VH in dB from one orbit, or from every orbit when it is None."""
        entry = self._find("s1", window, orbit)
        if entry is not None:
            return self.storage.read_raster(entry.path).astype(np.float32), entry
        stack = self.source.load_s1(self.geobox, window.start, window.end, orbit)
        values = s1.window_composite(stack)
        data = np.stack([values[p] for p in POLARISATIONS])
        entry = CachedComposite(
            sensor="s1",
            window=window,
            orbit=orbit,
            path=composite_path(self.tile, "s1", window, orbit, self.spec.pipeline_version),
            obs_count_mean=None,
            mixed_geometry=orbit is None,
            newest=max(stack.times).date() if stack.times else None,
        )
        self._keep(entry, data, nodata=float("nan"))
        return data, entry


Prediction = tuple[NDArray[np.uint8], NDArray[np.float32]]


def _predict(
    storage: Storage, ref: ModelRef, threads: int, kind: Kind, values: FloatArray
) -> Prediction:
    """Classes and certainty of the tile. Class 0 where an input channel is missing."""
    usable = np.isfinite(values).all(axis=0)[CORE, CORE]
    if not usable.any():
        return np.zeros(usable.shape, np.uint8), np.zeros(usable.shape, np.float32)
    inputs = Normaliser.from_file(STATS_FILE, kind).apply(values)
    return load_model(storage, ref, threads).predict(inputs, usable)


def _orbit(source: ImageSource, geobox: GeoBox, pre: Window, post: Window) -> int | None:
    """The orbit for both windows (spec §5.3), chosen from the catalogue footprints."""

    def covering(window: Window) -> list[int]:
        passes = source.s1_passes(geobox, window.start, window.end)
        return [p.orbit for p in passes if p.coverage >= s1.MIN_PASS_COVERAGE]

    return s1.choose_orbit(covering(pre), covering(post))


def process_tile(spec: TileSpec, source: ImageSource | None = None) -> TileOutput:
    """Make every layer of one tile and write it to storage."""
    started = time.perf_counter()
    if spec.pipeline_version != PIPELINE_VERSION:
        raise RuntimeError(
            f"the job needs pipeline {spec.pipeline_version}, this worker has {PIPELINE_VERSION}"
        )
    source = source or PlanetaryComputerSource()
    storage = open_storage(spec.storage)
    tile = TileId.parse(spec.tile_id)
    geobox = tile_geobox(tile)
    composites = Composites(spec, source, storage, tile, geobox)
    empty = np.zeros((TILE_PX, TILE_PX), np.uint8)
    severity: Prediction = empty, empty.astype(np.float32)
    radar: Prediction = severity
    pre_fallback = mixed = False
    s1_newest = s2_newest = None
    photos: dict[TileLayer, NDArray[np.uint8]] = {}

    if "s2" in spec.sensors:
        if spec.sev is None:
            raise RuntimeError("the job has no optical model")
        pre, pre_entry = composites.optical(spec.pre)
        earlier = previous_year(spec.pre)
        if (pre_entry.obs_count_mean or 0) < MIN_VIEWS and earlier.start >= FIRST_DAY:
            other, other_entry = composites.optical(earlier)
            if (other_entry.obs_count_mean or 0) > (pre_entry.obs_count_mean or 0):
                pre, pre_fallback = other, True
        post, post_entry = composites.optical(spec.post)
        s2_newest = post_entry.newest
        photos = {
            "before": true_colour(pre)[:, CORE, CORE],
            "after": true_colour(post)[:, CORE, CORE],
        }

        def bands(view: s2.S2Composite) -> FloatArray:
            return np.stack([view.reflectance(b) for b in s2.BANDS])

        severity = _predict(
            storage, spec.sev, spec.threads, "optical", optical_features(bands(pre), bands(post))
        )
        severity[0][post.smoke_suspect[CORE, CORE]] = 0

    if "s1" in spec.sensors:
        if spec.sar is None:
            raise RuntimeError("the job has no radar model")
        orbit = _orbit(source, geobox, spec.pre, spec.post)
        pre_db, _ = composites.radar(spec.pre, orbit)
        post_db, radar_entry = composites.radar(spec.post, orbit)
        s1_newest = radar_entry.newest
        # Without any pass there is no geometry to mix.
        mixed = orbit is None and s1_newest is not None
        radar = _predict(storage, spec.sar, spec.threads, "radar", radar_features(pre_db, post_db))

    land = source.load_worldcover(geobox)[CORE, CORE]
    water = np.isin(land, WORLDCOVER_NOT_LAND)
    severity[0][water] = 0
    radar[0][water] = 0
    best, used = best_available(severity[0], radar[0])
    certainty = np.where(used == 1, severity[1], radar[1])

    key, core_box = result_hash(spec), tile_geobox(tile, halo_px=0)

    def write(layer: TileLayer, classes: NDArray[np.uint8], sure: NDArray[np.float32]) -> str:
        """Band 1 is the class, band 2 how sure the model was, in percent."""
        path = tile_path(tile, key, layer)
        percent = np.where(classes > 0, np.floor(sure * 100 + 1e-4), 0).astype(np.uint8)
        storage.write_raster(path, np.stack([classes, percent]), core_box, nodata=0)
        return path

    paths: dict[TileLayer, str] = {name: tile_path(tile, key, name) for name in photos}
    for name, photo in photos.items():
        storage.write_raster(paths[name], photo, core_box, nodata=0)
    land_path = tile_path(tile, key, "land")
    storage.write_raster(land_path, land[np.newaxis], core_box, nodata=0)

    return TileOutput(
        severity_path=write("severity", *severity) if "s2" in spec.sensors else None,
        radar_path=write("radar", *radar) if "s1" in spec.sensors else None,
        best_path=write("best", best, certainty),
        source_path=write("source", used, certainty),
        before_path=paths.get("before"),
        after_path=paths.get("after"),
        land_path=land_path,
        pre_fallback=pre_fallback,
        mixed_geometry=mixed,
        s1_newest=s1_newest,
        s2_newest=s2_newest,
        new_composites=tuple(composites.made),
        cached_composites=composites.hits,
        seconds=time.perf_counter() - started,
    )


def usable_cache(
    entries: Sequence[CachedComposite], pre: Window, post: Window
) -> tuple[CachedComposite, ...]:
    """The composites a tile with these windows can need."""
    return in_windows(entries, pre, post, previous_year(pre))


def in_windows(entries: Sequence[CachedComposite], *windows: Window) -> tuple[CachedComposite, ...]:
    return tuple(e for e in entries if e.window in windows)
