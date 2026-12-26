"""Where images come from (spec §5.5).

ImageSource is the interface. PlanetaryComputerSource is the only v1 implementation.
"""

import logging
from collections.abc import Callable, Hashable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from typing import Any, Protocol

import numpy as np
import odc.stac
import planetary_computer  # type: ignore[import-untyped]
import pystac_client
from affine import Affine
from numpy.typing import NDArray
from odc.geo.geobox import GeoBox
from pystac import Item
from pystac_client.stac_api_io import StacApiIO
from shapely import union, union_all
from shapely.geometry import Polygon, box, shape
from shapely.geometry.base import BaseGeometry
from urllib3.util.retry import Retry

from terrascan.grid.tiling import PIXEL_SIZE_M, TILE_SIZE_PX, TileId, tile_bounds
from terrascan.logs import hide_signatures
from terrascan.pipeline.s1 import S1Stack
from terrascan.pipeline.s2 import BANDS, S2Stack, baseline_offset
from terrascan.pipeline.shared import SharedImages

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
HALO_PX = 32
MAX_CLOUD_COVER = 80
WORLDCOVER_VERSION = "2.0.0"  # the 2021 map (spec §6.1)

# Without these limits a server that stops answering blocks a read forever.
STAC_TIMEOUT_S = (10.0, 60.0)  # connect, read
GDAL_HTTP_OPTIONS: dict[str, Any] = {
    "GDAL_HTTP_CONNECTTIMEOUT": "10",
    "GDAL_HTTP_TIMEOUT": "60",
    # Give up on a transfer that stays below 1000 bytes/s for 20 s.
    "GDAL_HTTP_LOW_SPEED_LIMIT": "1000",
    "GDAL_HTTP_LOW_SPEED_TIME": "20",
    "GDAL_HTTP_MAX_RETRY": "5",
    "GDAL_HTTP_RETRY_DELAY": "1",
}


def _hide_in_log(record: logging.LogRecord) -> bool:
    record.msg, record.args = hide_signatures(record.getMessage()), None
    return True


# These libraries put the full signed URL in their messages when a read fails.
for _name in ("odc.loader._rio", "rasterio._env", "rasterio._err", "rasterio._io"):
    logging.getLogger(_name).addFilter(_hide_in_log)


class _KeptPool(ThreadPoolExecutor):
    """A pool that stays open after a with block.

    odc.stac closes its pool after every load. On Windows the GDAL threads then sometimes
    hang while they end, and the load never returns (docs/reviews/M1.md).
    """

    def __exit__(self, *_: object) -> None:
        return None


@cache
def _pool(threads: int) -> ThreadPoolExecutor:
    return _KeptPool(threads, thread_name_prefix="image-load")


@dataclass(frozen=True)
class S1Pass:
    """One radar pass over a tile, known from the catalogue alone."""

    orbit: int  # relative orbit
    time: datetime
    coverage: float  # share of the pixel grid inside the footprint


class ImageSource(Protocol):
    """Loads the scenes of a date window (both days included) onto a pixel grid."""

    def load_s2(self, geobox: GeoBox, start: date, end: date) -> S2Stack: ...

    def s1_passes(self, geobox: GeoBox, start: date, end: date) -> list[S1Pass]: ...

    def load_s1(
        self, geobox: GeoBox, start: date, end: date, orbit: int | None = None
    ) -> S1Stack: ...

    def load_worldcover(self, geobox: GeoBox) -> NDArray[np.uint8]: ...


def tile_geobox(tile: TileId, halo_px: int = HALO_PX) -> GeoBox:
    """Pixel grid of a tile plus a halo on every side."""
    minx, _, _, maxy = tile_bounds(tile)
    halo_m = halo_px * PIXEL_SIZE_M
    size = TILE_SIZE_PX + 2 * halo_px
    affine = Affine(PIXEL_SIZE_M, 0, minx - halo_m, 0, -PIXEL_SIZE_M, maxy + halo_m)
    return GeoBox((size, size), affine, f"EPSG:{tile.epsg}")


def needed_items(
    items: Iterable[Item], area: BaseGeometry, epsg: int, pass_of: Callable[[Item], Hashable]
) -> list[Item]:
    """Drop items that add nothing to their pass, so nothing is downloaded twice.

    Neighbouring Sentinel-2 tiles overlap, and tiles near a zone edge exist in both zones.
    Items already in the target zone come first, because they need no reprojection.
    area is in lon/lat, like the item footprints.
    """
    ordered = sorted(items, key=lambda i: (i.properties.get("proj:code") != f"EPSG:{epsg}", i.id))
    covered: dict[Hashable, BaseGeometry] = {}
    kept = []
    for item in ordered:
        if item.geometry is None:
            continue
        part = shape(item.geometry).buffer(0).intersection(area)
        before = covered.get(pass_of(item), Polygon())
        after = union(before, part)
        if after.area > before.area + 1e-6 * area.area:
            covered[pass_of(item)] = after
            kept.append(item)
    return kept


def _s2_pass(item: Item) -> str:
    return str(item.properties["s2:datatake_id"])


def _s1_pass(item: Item) -> str:
    # The catalogue spells the platform in both upper and lower case.
    return f"{item.properties['platform'].lower()}-{item.properties['sat:absolute_orbit']}"


def _utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _item_time(item: Item) -> datetime:
    if item.datetime is None:
        raise ValueError(f"{item.id} has no datetime")
    return _utc(item.datetime)


@dataclass(frozen=True)
class PlanetaryComputerSource:
    """Sentinel-2 L2A and Sentinel-1 RTC from Microsoft Planetary Computer. No account."""

    polarisations: tuple[str, str] = ("vv", "vh")
    threads: int = 8
    s2_bands: tuple[str, ...] = BANDS  # fewer bands load faster, B02 is needed for smoke
    shared: SharedImages | None = None  # with neighbouring tiles, see tile_group

    def load_s2(self, geobox: GeoBox, start: date, end: date) -> S2Stack:
        items = self._search(
            "sentinel-2-l2a", geobox, start, end, {"eo:cloud_cover": {"lt": MAX_CLOUD_COVER}}
        )
        items = needed_items(items, _area(geobox), _epsg(geobox), _s2_pass)
        if not items:
            empty = np.zeros((0, *geobox.shape), np.uint16)
            return S2Stack(
                dict.fromkeys(self.s2_bands, empty),
                empty.astype(np.uint8),
                np.zeros(0, np.uint16),
                (),
            )
        data, first = self._load(
            items, geobox, [*self.s2_bands, "SCL"], _s2_pass, nodata=0, dtype="uint16"
        )
        return S2Stack(
            bands={b: data[b].to_numpy() for b in self.s2_bands},
            scl=data["SCL"].to_numpy().astype(np.uint8),
            offsets=np.array(
                [baseline_offset(i.properties["s2:processing_baseline"]) for i in first],
                dtype=np.uint16,
            ),
            times=tuple(_item_time(i) for i in first),
        )

    def _s1_items(self, geobox: GeoBox, start: date, end: date) -> list[Item]:
        # Over Canada many passes record HH and HV instead of VV and VH (T-1.1).
        wanted = {p.upper() for p in self.polarisations}
        items = [
            i
            for i in self._search("sentinel-1-rtc", geobox, start, end, {})
            if wanted <= set(i.properties["sar:polarizations"])
        ]
        return needed_items(items, _area(geobox), _epsg(geobox), _s1_pass)

    def s1_passes(self, geobox: GeoBox, start: date, end: date) -> list[S1Pass]:
        """The passes of a window, without loading them. The worker chooses the orbit with it."""
        area = _area(geobox)
        passes: dict[str, list[Item]] = {}
        for item in self._s1_items(geobox, start, end):
            passes.setdefault(_s1_pass(item), []).append(item)
        return [
            S1Pass(
                orbit=int(group[0].properties["sat:relative_orbit"]),
                time=min(_item_time(i) for i in group),
                coverage=union_all([shape(i.geometry).buffer(0) for i in group if i.geometry])
                .intersection(area)
                .area
                / area.area,
            )
            for group in passes.values()
        ]

    def load_s1(self, geobox: GeoBox, start: date, end: date, orbit: int | None = None) -> S1Stack:
        """Every pass of the window, or only the passes of one relative orbit."""
        items = [
            i
            for i in self._s1_items(geobox, start, end)
            if orbit is None or int(i.properties["sat:relative_orbit"]) == orbit
        ]
        if not items:
            empty = np.zeros((0, *geobox.shape), np.float32)
            return S1Stack(dict.fromkeys(self.polarisations, empty), (), ())
        data, first = self._load(
            items, geobox, list(self.polarisations), _s1_pass, nodata=np.nan, dtype="float32"
        )
        bands = {}
        for name in self.polarisations:
            values = data[name].to_numpy()
            # Gamma0 is always positive. Anything else is fill.
            bands[name] = np.where(values > 0, values, np.nan).astype(np.float32)
        return S1Stack(
            bands=bands,
            orbits=tuple(int(i.properties["sat:relative_orbit"]) for i in first),
            times=tuple(_item_time(i) for i in first),
        )

    def load_worldcover(self, geobox: GeoBox) -> NDArray[np.uint8]:
        """ESA WorldCover classes on the pixel grid. 0 where there is no data."""
        items = [
            i
            for i in self._search(
                "esa-worldcover", geobox, date(2021, 1, 1), date(2021, 12, 31), {}
            )
            if i.properties.get("esa_worldcover:product_version") == WORLDCOVER_VERSION
        ]
        if not items:
            return np.zeros(geobox.shape, np.uint8)
        odc.stac.configure_rio(cloud_defaults=True, **GDAL_HTTP_OPTIONS)
        data = odc.stac.load(
            items,
            bands=["map"],
            geobox=geobox,
            groupby=lambda _item, _parsed, _index: 0,  # one map, from several 3-degree tiles
            resampling="nearest",
            nodata=0,
            dtype="uint8",
            patch_url=self._address(items, ["map"]),
            pool=_pool(self.threads),
        )
        classes: NDArray[np.uint8] = data["map"].isel(time=0).to_numpy()
        return classes

    def _search(
        self, collection: str, geobox: GeoBox, start: date, end: date, query: dict[str, Any]
    ) -> list[Item]:
        """The items that touch the tile. A group asks once, for all its tiles."""
        if self.shared is None:
            return self._ask(collection, geobox, start, end, query)
        whole = self.shared.area
        items = self.shared.search(
            (collection, start, end), lambda: self._ask(collection, whole, start, end, query)
        )
        area = box(*_area(geobox).bounds)
        return [i for i in items if i.geometry is not None and shape(i.geometry).intersects(area)]

    def _ask(
        self, collection: str, geobox: GeoBox, start: date, end: date, query: dict[str, Any]
    ) -> list[Item]:
        retry = Retry(
            total=5, backoff_factor=1, status_forcelist=[429, 502, 503, 504], allowed_methods=None
        )
        stac_io = StacApiIO(max_retries=retry, timeout=STAC_TIMEOUT_S)
        client = pystac_client.Client.open(STAC_URL, stac_io=stac_io)
        search = client.search(
            collections=[collection],
            bbox=list(_area(geobox).bounds),
            datetime=f"{start.isoformat()}/{end.isoformat()}",
            query=query or None,
        )
        return list(search.items())

    def _address(self, items: Sequence[Item], bands: list[str]) -> Callable[[str], str]:
        """Where to read a file: at its signed address, or from the copy of the group."""
        if self.shared is None:
            sign: Callable[[str], str] = planetary_computer.sign
            return sign
        copies = self.shared.fetch(i.assets[b].href for i in items for b in bands)
        return lambda url: copies.get(url) or planetary_computer.sign(url)

    def _load(
        self,
        items: Sequence[Item],
        geobox: GeoBox,
        bands: list[str],
        pass_of: Callable[[Item], str],
        nodata: float,
        dtype: str,
    ) -> tuple[Any, list[Item]]:
        """Load one time step per pass. Also returns the first item of each pass, in order."""
        by_pass: dict[str, list[Item]] = {}
        for item in items:
            by_pass.setdefault(pass_of(item), []).append(item)
        # Time order between passes, needed_items order inside a pass: the first item with
        # data wins, so tiles in the target zone are preferred.
        passes = sorted(by_pass.values(), key=lambda group: _item_time(group[0]))
        order = {item.id: n for n, group in enumerate(passes) for item in group}
        odc.stac.configure_rio(cloud_defaults=True, **GDAL_HTTP_OPTIONS)
        data = odc.stac.load(
            [item for group in passes for item in group],
            bands=bands,
            geobox=geobox,
            groupby=lambda item, _parsed, _index: order[item.id],
            preserve_original_order=True,
            resampling={"*": "bilinear", "SCL": "nearest"},
            nodata=nodata,
            dtype=dtype,
            patch_url=self._address(items, bands),
            pool=_pool(self.threads),
        )
        if data.sizes["time"] != len(passes):
            raise RuntimeError(f"expected {len(passes)} passes, loaded {data.sizes['time']}")
        return data, [group[0] for group in passes]


def _area(geobox: GeoBox) -> BaseGeometry:
    area: BaseGeometry = geobox.extent.to_crs("EPSG:4326").geom
    return area


def _epsg(geobox: GeoBox) -> int:
    epsg = geobox.crs.epsg if geobox.crs is not None else None
    if epsg is None:
        raise ValueError("the pixel grid needs an EPSG code")
    return int(epsg)
