"""Train, validation and test splits (spec §6.4, ADR 0012, ADR 0019).

    python -m terrascan.labels.splits

Writes config/splits.toml (fires per split, seed, versions) and config/split_tiles.csv
(every chip with its split). Both are frozen at the end of M2: after that they only change
through a new ADR.
"""

import argparse
import csv
import hashlib
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

from terrascan.grid.tiling import TileId, tile_bounds

ROOT = Path(__file__).resolve().parents[2]
SPLITS_FILE = ROOT / "config" / "splits.toml"
TILES_FILE = ROOT / "config" / "split_tiles.csv"

SEED = "terrascan-splits-1"
VALIDATION_SHARE = 0.15
NL_BUFFER_KM = 10.0
DISTANCE_CRS = 3978  # Canada Atlas Lambert: one metric CRS for fires in different UTM zones

TEST, VALIDATION, TRAIN = "test", "validation", "train"
SPLITS = (TEST, VALIDATION, TRAIN)  # also the priority when two splits share a tile


@dataclass(frozen=True)
class SplitFire:
    source_id: str
    ecozone: str
    in_nl: bool


@dataclass(frozen=True)
class SplitTile:
    fire: str
    tile: str
    split: str
    nl_distance_km: float | None  # to the nearest NL fire, None for NL fires


def round_half_up(value: float) -> int:
    """round(0.15 x n) of spec §6.4. Python's round() would send 2.5 to 2."""
    return math.floor(value + 0.5)


def assign_fires(fires: Iterable[SplitFire], seed: str = SEED) -> dict[str, str]:
    """Split of each fire: NL is test, then round(0.15 n) per ecozone to validation."""
    split = {f.source_id: TEST for f in fires if f.in_nl}
    by_ecozone: dict[str, list[str]] = defaultdict(list)
    for fire in fires:
        if not fire.in_nl:
            by_ecozone[fire.ecozone].append(fire.source_id)
    for members in by_ecozone.values():
        ordered = sorted(members, key=lambda i: hashlib.sha256(f"{seed}|{i}".encode()).hexdigest())
        n_validation = round_half_up(VALIDATION_SHARE * len(ordered))
        for n, source_id in enumerate(ordered):
            split[source_id] = VALIDATION if n < n_validation else TRAIN
    return split


def to_distance_crs(geom: BaseGeometry, epsg: int) -> BaseGeometry:
    """Reproject from EPSG:epsg into DISTANCE_CRS."""
    move = Transformer.from_crs(epsg, DISTANCE_CRS, always_xy=True)
    return shapely.transform(geom, lambda xy: np.column_stack(move.transform(xy[:, 0], xy[:, 1])))


def tile_shape(tile: str) -> BaseGeometry:
    """The tile's square in DISTANCE_CRS, densified so the edges stay close after reprojection."""
    parsed = TileId.parse(tile)
    square = shapely.segmentize(box(*tile_bounds(parsed)), 256.0)
    return to_distance_crs(square, parsed.epsg)


def assign_tiles(
    chips: Mapping[str, Sequence[str]],
    fire_split: Mapping[str, str],
    nl_fires: BaseGeometry,
) -> tuple[list[SplitTile], dict[str, int]]:
    """Split of each chip, and the number of chips dropped for each reason.

    chips: tiles by fire. nl_fires: union of the NL test fire perimeters in DISTANCE_CRS.
    A tile used by fires of two splits stays only in the first of SPLITS. A non-NL tile
    within NL_BUFFER_KM of an NL fire is dropped (ADR 0005).
    """
    best: dict[str, str] = {}
    for fire, tiles in chips.items():
        for tile in tiles:
            split = fire_split[fire]
            if tile not in best or SPLITS.index(split) < SPLITS.index(best[tile]):
                best[tile] = split
    shapely.prepare(nl_fires)
    kept: list[SplitTile] = []
    dropped = {"shared_with_other_split": 0, "near_nl_fire": 0}
    for fire in sorted(chips):
        split = fire_split[fire]
        for tile in sorted(chips[fire]):
            if best[tile] != split:
                dropped["shared_with_other_split"] += 1
                continue
            if split == TEST:
                kept.append(SplitTile(fire, tile, split, None))
                continue
            distance_km = shapely.distance(tile_shape(tile), nl_fires) / 1000
            if distance_km < NL_BUFFER_KM:
                dropped["near_nl_fire"] += 1
                continue
            kept.append(SplitTile(fire, tile, split, round(distance_km, 1)))
    return kept, dropped


def toml_list(values: Iterable[str]) -> str:
    items = sorted(values)
    return "[\n" + "".join(f'  "{v}",\n' for v in items) + "]" if items else "[]"


def write_splits(
    path: Path,
    fire_split: Mapping[str, str],
    versions: Mapping[str, str],
    dropped: Mapping[str, int],
) -> None:
    """config/splits.toml. Written by hand: tomllib only reads."""
    lines = [
        "# Frozen at the end of M2 (ADR 0012, ADR 0019). Change only through a new ADR.",
        "# Written by: python -m terrascan.labels.splits",
        "",
        f'seed = "{SEED}"',
        *(f'{key} = "{value}"' for key, value in sorted(versions.items())),
        "",
        "[dropped_tiles]",
        *(f"{key} = {value}" for key, value in sorted(dropped.items())),
        "",
        "[fires]",
        *(f"{s} = {toml_list(f for f, v in fire_split.items() if v == s)}" for s in SPLITS),
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def write_tiles(path: Path, tiles: Sequence[SplitTile]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["fire", "tile", "split", "nl_distance_km"])
        for t in sorted(tiles, key=lambda t: (SPLITS.index(t.split), t.fire, t.tile)):
            writer.writerow(
                [t.fire, t.tile, t.split, "" if t.nl_distance_km is None else t.nl_distance_km]
            )


def read_tiles(path: Path = TILES_FILE) -> list[SplitTile]:
    with path.open(encoding="utf-8") as file:
        return [
            SplitTile(
                r["fire"],
                r["tile"],
                r["split"],
                float(r["nl_distance_km"]) if r["nl_distance_km"] else None,
            )
            for r in csv.DictReader(file)
        ]


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - database and chips
    from geoalchemy2.shape import to_shape
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from terrascan.db.engine import create_db_engine
    from terrascan.db.models import Fire
    from terrascan.labels import chips, severity
    from terrascan.pipeline.version import PIPELINE_VERSION

    argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None).parse_args(
        argv
    )
    with chips.SELECTION_FILE.open(encoding="utf-8") as file:
        selected = [r for r in csv.DictReader(file) if r["status"] == "selected"]
    fires = [SplitFire(r["source_id"], r["ecozone"], r["in_nl"] == "1") for r in selected]
    fire_split = assign_fires(fires)
    tiles = {
        f.source_id: chips.chosen_tiles(chips.CHIPS_DIR / f.source_id, f.source_id, f.in_nl)
        for f in fires
    }
    nl_ids = [f.source_id for f in fires if f.in_nl]
    with Session(create_db_engine()) as session:
        rows = session.execute(
            select(Fire.geom, Fire.source_version).where(
                Fire.source == "nbac", Fire.source_id.in_(nl_ids)
            )
        ).all()
        versions = sorted({r.source_version for r in session.execute(
            select(Fire.source_version).where(Fire.source == "nbac").distinct()
        ) if r.source_version})  # fmt: skip
    nl_union = to_distance_crs(shapely.union_all([to_shape(r.geom) for r in rows]), 4326)
    kept, dropped = assign_tiles(tiles, fire_split, nl_union)
    with_tiles = {t.fire for t in kept}
    empty = [f for f in fire_split if f not in with_tiles]
    for fire in empty:
        fire_split.pop(fire)
    dropped["fires_without_tiles"] = len(empty)
    write_splits(
        SPLITS_FILE,
        fire_split,
        {
            "nbac_versions": ", ".join(versions),
            "label_version": str(severity.LABEL_VERSION),
            "pipeline_version": PIPELINE_VERSION,
        },
        dropped,
    )
    write_tiles(TILES_FILE, kept)
    count: dict[str, int] = defaultdict(int)
    for t in kept:
        count[t.split] += 1
    print("fires", {s: sum(v == s for v in fire_split.values()) for s in SPLITS})
    print("tiles", dict(count), "dropped", dropped)


if __name__ == "__main__":  # pragma: no cover
    main()
