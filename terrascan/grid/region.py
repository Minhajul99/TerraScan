"""Region boundaries: Canada + 5 km buffer, and Newfoundland and Labrador.

- Canada + 5 km decides `outside_region` in polygon validation (spec §10.1).
- NL decides which fires are test-only (spec §6.4, ADR 0005).

The GeoJSON files in `config/region/` are built once from the Statistics Canada
2021 province boundary file with `python -m terrascan.grid.region <zip>`.
Source, licence and checksum are in `config/region/README.md`.
"""

import argparse
import hashlib
import json
from collections.abc import Sequence
from functools import cache
from pathlib import Path

import numpy as np
import shapely
from numpy.typing import NDArray
from pyproj import Transformer
from shapely.geometry.base import BaseGeometry

REGION_DIR = Path(__file__).resolve().parents[2] / "config" / "region"
CANADA_FILE = "canada_buffer_5km.geojson"
NL_FILE = "nl.geojson"

# Statistics Canada Lambert, the CRS of the source file. Buffers are in metres here.
SOURCE_EPSG = 3347
NL_PRUID = "10"

# The spec asks for Canada + 5 km. Simplifying is done twice (before and after
# buffering), and each pass can pull the edge in by up to CANADA_SIMPLIFY_M.
# Buffering by 5 km + 2 * CANADA_SIMPLIFY_M keeps the edge at least 5 km out.
CANADA_MIN_REACH_M = 5000.0
CANADA_SIMPLIFY_M = 200.0
CANADA_BUFFER_M = CANADA_MIN_REACH_M + 2 * CANADA_SIMPLIFY_M  # 5400 m
# NL is only used to test whether a fire's centroid is in NL, so 250 m is enough.
# It keeps the GeoJSON under the 1 MB pre-commit limit.
NL_SIMPLIFY_M = 250.0
# Islands under 1 km² are dropped: spec §6.2 only selects fires of at least 1 km².
NL_MIN_PART_AREA_M2 = 1_000_000.0
# 6 decimal places of a degree is about 0.1 m.
COORD_GRID_DEG = 1e-6


def build_buffered_union(
    geoms: Sequence[BaseGeometry], buffer_m: float, simplify_m: float
) -> BaseGeometry:
    """Union the geometries, grow by buffer_m, and simplify by simplify_m (projected, metres).

    The result reaches at least buffer_m - 2 * simplify_m beyond the input edges.
    """
    if 2 * simplify_m >= buffer_m:
        raise ValueError("2 * simplify_m must be smaller than buffer_m")

    # Simplify each input first. The full-resolution coastline is hundreds of MB,
    # too large to buffer in one piece.
    simple = [shapely.simplify(g, simplify_m, preserve_topology=True) for g in geoms]

    # Buffer every polygon part (each island) on its own, then union the results.
    # This gives the same shape as buffering the union, with far less memory.
    parts = shapely.get_parts(simple)
    grown_parts = shapely.buffer(parts, buffer_m)
    grown = shapely.union_all(grown_parts)

    # Buffering adds many arc vertices. Simplify once more to keep the file small.
    return shapely.simplify(grown, simplify_m, preserve_topology=True)


def build_simplified(
    geom: BaseGeometry, simplify_m: float, min_part_area_m2: float = 0.0
) -> BaseGeometry:
    """Simplify a polygon by simplify_m and drop parts smaller than min_part_area_m2.

    Units are projected metres. The result is always valid.
    """
    # Drop small islands first. They are most of the vertices and can't hold a fire
    # big enough to be selected (spec §6.2).
    parts = shapely.get_parts(geom)
    kept = parts[shapely.area(parts) >= min_part_area_m2]
    merged = shapely.MultiPolygon(list(kept))
    simple = shapely.simplify(merged, simplify_m, preserve_topology=True)
    return shapely.make_valid(simple)


def to_wgs84(geom: BaseGeometry, src_epsg: int) -> BaseGeometry:
    """Reproject to lon/lat (EPSG:4326) and round coordinates to about 0.1 m."""
    tf = Transformer.from_crs(src_epsg, 4326, always_xy=True)

    def reproject(coords: NDArray[np.float64]) -> NDArray[np.float64]:
        lon, lat = tf.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([lon, lat])

    lonlat = shapely.transform(geom, reproject)
    return shapely.make_valid(shapely.set_precision(lonlat, COORD_GRID_DEG))


def write_geojson(geom: BaseGeometry, path: Path, properties: dict[str, object]) -> None:
    """Write one geometry as a GeoJSON FeatureCollection with a single feature."""
    feature = {
        "type": "Feature",
        "properties": properties,
        "geometry": json.loads(shapely.to_geojson(geom)),
    }
    collection = {"type": "FeatureCollection", "features": [feature]}
    path.write_text(
        json.dumps(collection, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
    )


@cache
def load_region(filename: str) -> BaseGeometry:
    """Load a region from config/region/ (lon/lat), prepared for fast point tests."""
    data = json.loads((REGION_DIR / filename).read_text(encoding="utf-8"))
    geom = shapely.from_geojson(json.dumps(data["features"][0]["geometry"]))
    shapely.prepare(geom)
    return geom


def canada_region() -> BaseGeometry:
    """Canada plus a 5 km buffer, lon/lat."""
    return load_region(CANADA_FILE)


def nl_region() -> BaseGeometry:
    """Newfoundland and Labrador, lon/lat."""
    return load_region(NL_FILE)


NL_REACH_M = 6000.0  # areas go up to 5 km out to sea, and the NL outline is simplified


@cache
def _nl_reach() -> BaseGeometry:
    to_lambert = Transformer.from_crs(4326, SOURCE_EPSG, always_xy=True)
    lambert = shapely.transform(
        nl_region(), lambda xy: np.column_stack(to_lambert.transform(xy[:, 0], xy[:, 1]))
    )
    reach = shapely.buffer(shapely.simplify(lambert, NL_SIMPLIFY_M), NL_REACH_M)
    shapely.prepare(reach)
    return reach


def in_nl(area: BaseGeometry) -> bool:
    """Whether an area (lon/lat) is in NL, where the building and road data is (spec §8.1)."""
    to_lambert = Transformer.from_crs(4326, SOURCE_EPSG, always_xy=True)
    lambert = shapely.transform(
        area, lambda xy: np.column_stack(to_lambert.transform(xy[:, 0], xy[:, 1]))
    )
    return bool(_nl_reach().covers(lambert))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def build_from_statcan(zip_path: Path, out_dir: Path) -> None:  # pragma: no cover - needs data
    """Build both region files from the StatCan 2021 province boundary zip (lpr_000b21a_e.zip)."""
    import geopandas as gpd  # type: ignore[import-untyped]  # heavy, only needed here

    provinces = gpd.read_file(f"zip://{zip_path}")
    epsg = provinces.crs.to_epsg()
    if epsg != SOURCE_EPSG:
        raise ValueError(f"expected EPSG:{SOURCE_EPSG}, got {provinces.crs}")
    source = {"source_file": zip_path.name, "source_sha256": _sha256(zip_path)}

    canada = build_buffered_union(list(provinces.geometry), CANADA_BUFFER_M, CANADA_SIMPLIFY_M)
    write_geojson(
        to_wgs84(canada, SOURCE_EPSG),
        out_dir / CANADA_FILE,
        {
            "name": "Canada + 5 km",
            "buffer_m": CANADA_BUFFER_M,
            "simplify_m": CANADA_SIMPLIFY_M,
            **source,
        },
    )

    nl_rows = provinces[provinces["PRUID"].astype(str) == NL_PRUID]
    if len(nl_rows) != 1:
        raise ValueError(f"expected one row with PRUID {NL_PRUID}, got {len(nl_rows)}")
    nl = build_simplified(nl_rows.geometry.iloc[0], NL_SIMPLIFY_M, NL_MIN_PART_AREA_M2)
    write_geojson(
        to_wgs84(nl, SOURCE_EPSG),
        out_dir / NL_FILE,
        {"name": "Newfoundland and Labrador", "simplify_m": NL_SIMPLIFY_M, **source},
    )


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - CLI
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("zip_path", type=Path, help="path to lpr_000b21a_e.zip")
    parser.add_argument("--out-dir", type=Path, default=REGION_DIR)
    args = parser.parse_args(argv)
    build_from_statcan(args.zip_path, args.out_dir)


if __name__ == "__main__":  # pragma: no cover
    main()
