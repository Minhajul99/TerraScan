"""Training chips: model inputs and labels per tile (spec §6, ADR 0019).

    python -m terrascan.labels.chips

For every selected fire, the tiles of the frozen grid over its perimeter and its 2 km ring.
Each kept tile gets a compressed .npz with the composites and labels, and every tile looked
at gets a .json summary. A tile with a summary is done, so a stopped run continues.

Chips hold composites, not model channels. terrascan.pipeline.features turns them into
channels, the same way the worker does.
"""

import argparse
import csv
import hashlib
import json
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from numpy.typing import NDArray
from pyproj import Transformer
from shapely.geometry.base import BaseGeometry

from terrascan.grid.tiling import TileId, tiles_covering_utm, utm_epsg
from terrascan.labels import severity
from terrascan.logs import hide_signatures
from terrascan.pipeline import s1, s2
from terrascan.pipeline.isolate import IsolatedTimeoutError, run_isolated
from terrascan.pipeline.source import PlanetaryComputerSource, tile_geobox
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import Window, fire_windows, previous_year

ROOT = Path(__file__).resolve().parents[2]
CHIPS_DIR = ROOT / "data" / "chips" / f"labels-v{severity.LABEL_VERSION}"
SELECTION_FILE = ROOT / "config" / "fire_selection.csv"

MAX_TILES_PER_FIRE = 40  # training and validation fires only (ADR 0019)
MIN_LABELLED_SHARE = 0.05  # training and validation fires only
ORDER_SEED = "terrascan-chips-1"
TILES_PER_PROCESS = 4
TILE_TIMEOUT_S = 240.0
WORKERS = 8
TILE_PIXELS = 256 * 256


@dataclass(frozen=True)
class FireJob:
    """What the exporter needs to know about one selected fire."""

    source_id: str
    in_nl: bool
    perimeter_wkb: bytes  # lon/lat
    pre: Window
    post: Window
    extended: Window
    earlier: Window | None

    def windows(self) -> dict[str, Window]:
        found = {"pre": self.pre, "post": self.post, "extended": self.extended}
        return found | ({"earlier": self.earlier} if self.earlier else {})


def pre_window(start: date, end: date, pre_previous_year: bool) -> Window:
    """The pre window the selection used: shifted for the season, or by the fallback."""
    windows = fire_windows(start, end)
    if pre_previous_year and not windows.pre_shifted:
        return previous_year(windows.pre)
    return windows.pre


def fire_tiles(perimeter: BaseGeometry) -> tuple[int, BaseGeometry, list[TileId]]:
    """UTM zone, the perimeter in it, and the tiles over the perimeter and its ring."""
    centre = perimeter.centroid
    epsg = utm_epsg(centre.x, centre.y)
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True)
    utm = shapely.transform(
        perimeter, lambda xy: np.column_stack(to_utm.transform(xy[:, 0], xy[:, 1]))
    )
    return epsg, utm, tiles_covering_utm(utm.buffer(severity.RING_M), epsg, max_tiles=10**6)


def order_key(source_id: str, tile: str) -> str:
    """Sort key of a random order that is the same in every run."""
    return hashlib.sha256(f"{ORDER_SEED}|{source_id}|{tile}".encode()).hexdigest()


def tile_order(source_id: str, tiles: Sequence[TileId]) -> list[str]:
    return sorted((str(t) for t in tiles), key=lambda t: order_key(source_id, t))


def keeps(labels: severity.FireLabels, in_nl: bool) -> bool:
    """NL test tiles are kept with any label, other tiles need MIN_LABELLED_SHARE."""
    labelled = int((labels.optical > 0).sum())
    return labelled > 0 if in_nl else labelled >= MIN_LABELLED_SHARE * labels.optical.size


def chip_arrays(
    pre: s2.S2Composite,
    post: s2.S2Composite,
    radar: s1.S1Change,
    labels: severity.FireLabels,
) -> dict[str, NDArray[Any]]:
    """What one .npz holds. Bands in s2.BANDS and features.POLARISATIONS order."""

    def stack(view: s2.S2Composite) -> NDArray[np.uint16]:
        return np.stack([view.bands[b] for b in s2.BANDS])

    def db(values: Mapping[str, NDArray[np.float32]]) -> NDArray[np.float16]:
        return np.stack([values[p] for p in ("vv", "vh")]).astype(np.float16)

    return {
        "s2_pre": stack(pre),  # reflectance / 1e-4, only valid where s2_pre_views > 0
        "s2_post": stack(post),
        "s2_pre_views": np.minimum(pre.obs_count, 255).astype(np.uint8),
        "s2_post_views": np.minimum(post.obs_count, 255).astype(np.uint8),
        "s2_pre_smoke": pre.smoke_suspect,
        "s2_post_smoke": post.smoke_suspect,
        "s1_pre_db": db(radar.pre_db),  # NaN = no data
        "s1_post_db": db(radar.post_db),
        "label_optical": labels.optical,
        "label_radar": labels.radar,
    }


def _date(moment: datetime | None) -> str | None:
    return None if moment is None else moment.date().isoformat()


def _write_atomic(path: Path, write: Any) -> None:
    temporary = path.with_name(path.name + ".part")
    with temporary.open("wb") as file:
        write(file)
    temporary.replace(path)


def export_tile(job: FireJob, perimeter: BaseGeometry, tile: TileId, out: Path) -> dict[str, Any]:
    """Make, check and write one tile. Returns its summary, which is also written."""
    severity.check_label_windows(job.post, job.extended)
    geobox = tile_geobox(tile, halo_px=0)
    full = PlanetaryComputerSource()
    thin = PlanetaryComputerSource(s2_bands=severity.LABEL_BANDS)

    def view(source: PlanetaryComputerSource, window: Window) -> s2.S2Composite:
        return s2.composite(source.load_s2(geobox, window.start, window.end))

    pre = view(full, job.pre)
    labels = severity.labels_from_composites(
        pre,
        view(thin, job.extended),
        full.load_worldcover(geobox),
        perimeter,
        geobox,
        None if job.earlier is None else view(thin, job.earlier),
    )
    summary: dict[str, Any] = {
        "fire": job.source_id,
        "tile": str(tile),
        "in_nl": job.in_nl,
        "optical_counts": np.bincount(labels.optical.ravel(), minlength=5).tolist(),
        "label_version": severity.LABEL_VERSION,
        "pipeline_version": PIPELINE_VERSION,
    } | {f"{name}_window": f"{w.start}/{w.end}" for name, w in job.windows().items()}
    if keeps(labels, job.in_nl):
        post = view(full, job.post)
        radar = s1.change(
            full.load_s1(geobox, job.pre.start, job.pre.end),
            full.load_s1(geobox, job.post.start, job.post.end),
        )
        arrays = chip_arrays(pre, post, radar, labels)
        _write_atomic(out / f"{tile}.npz", lambda f: np.savez_compressed(f, **arrays))  # type: ignore[arg-type]
        summary |= {
            "status": "kept",
            "radar_counts": np.bincount(labels.radar.ravel(), minlength=3).tolist(),
            "s2_pre_valid": round(float((pre.obs_count > 0).mean()), 4),
            "s2_post_valid": round(float((post.obs_count > 0).mean()), 4),
            "s2_post_smoke": round(float(post.smoke_suspect.mean()), 4),
            "s1_valid": round(float(np.isfinite(arrays["s1_post_db"]).all(axis=0).mean()), 4),
            "s1_orbit": radar.orbit,
            "mixed_geometry": radar.mixed_geometry,
            "s2_newest": _date(post.newest),
            "s1_newest": _date(radar.newest),
        }
    else:
        summary["status"] = "few_labels"
    _write_atomic(out / f"{tile}.json", lambda f: f.write(json.dumps(summary).encode()))
    return summary


def export_tiles(job: FireJob, tiles: Sequence[str], out: str) -> list[dict[str, Any]]:
    """Several tiles of one fire, in a process of its own (see run_isolated)."""
    _, perimeter, _ = fire_tiles(shapely.from_wkb(job.perimeter_wkb))
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    done = []
    for name in tiles:
        if not (folder / f"{name}.json").exists():
            done.append(export_tile(job, perimeter, TileId.parse(name), folder))
    return done


def read_summaries(folder: Path) -> dict[str, dict[str, Any]]:
    """Summaries already written for one fire, by tile."""
    found = {}
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        found[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return found


def export_fire(job: FireJob, root: Path = CHIPS_DIR) -> dict[str, int]:
    """All tiles of one fire up to the cap. Tiles are done in a fixed order, a few at a time."""
    _, _, tiles = fire_tiles(shapely.from_wkb(job.perimeter_wkb))
    ordered = tile_order(job.source_id, tiles)
    folder = root / job.source_id
    cap = len(ordered) if job.in_nl else MAX_TILES_PER_FIRE
    failed = 0
    for first in range(0, len(ordered), TILES_PER_PROCESS):
        summaries = read_summaries(folder)
        if sum(s["status"] == "kept" for s in summaries.values()) >= cap:
            break
        batch = ordered[first : first + TILES_PER_PROCESS]
        if all(t in summaries for t in batch):
            continue
        try:
            run_isolated(
                export_tiles,
                job,
                batch,
                str(folder),
                timeout_s=TILE_TIMEOUT_S * len(batch),
            )
        except (IsolatedTimeoutError, RuntimeError) as error:
            failed += 1
            print(job.source_id, batch, "failed:", hide_signatures(str(error))[:200], flush=True)
    kept = chosen_tiles(folder, job.source_id, job.in_nl)
    looked_at = len(read_summaries(folder))
    return {"tiles": len(ordered), "looked_at": looked_at, "kept": len(kept), "failed": failed}


def chosen_tiles(folder: Path, source_id: str, in_nl: bool) -> list[str]:
    """The kept tiles of one fire that are inside the cap, in tile order."""
    kept = [t for t, s in read_summaries(folder).items() if s["status"] == "kept"]
    ordered = sorted(kept, key=lambda t: order_key(source_id, t))
    return ordered if in_nl else ordered[:MAX_TILES_PER_FIRE]


def load_jobs() -> list[FireJob]:  # pragma: no cover - database
    from geoalchemy2.shape import to_shape
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from terrascan.db.engine import create_db_engine
    from terrascan.db.models import Fire

    with SELECTION_FILE.open(encoding="utf-8") as file:
        chosen = {r["source_id"]: r for r in csv.DictReader(file) if r["status"] == "selected"}
    with Session(create_db_engine()) as session:
        rows = session.execute(
            select(Fire.source_id, Fire.geom, Fire.start_date, Fire.end_date).where(
                Fire.source == "nbac", Fire.source_id.in_(list(chosen))
            )
        ).all()
    jobs = []
    for row in sorted(rows, key=lambda r: r.source_id):
        record = chosen[row.source_id]
        windows = fire_windows(row.start_date, row.end_date)
        jobs.append(
            FireJob(
                source_id=row.source_id,
                in_nl=record["in_nl"] == "1",
                perimeter_wkb=shapely.to_wkb(to_shape(row.geom)),
                pre=pre_window(row.start_date, row.end_date, record["pre_previous_year"] == "1"),
                post=windows.post,
                extended=windows.extended,
                earlier=severity.EARLIER_BURNS.get(row.source_id),
            )
        )
    return jobs


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network and database
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument("--fires", nargs="*", help="only these fire IDs")
    args = parser.parse_args(argv)
    jobs = [j for j in load_jobs() if not args.fires or j.source_id in args.fires]
    print(f"{len(jobs)} fires", flush=True)
    with ThreadPoolExecutor(args.workers) as pool:
        for job, result in zip(jobs, pool.map(export_fire, jobs), strict=True):
            print(job.source_id, result, flush=True)


if __name__ == "__main__":  # pragma: no cover
    main()
