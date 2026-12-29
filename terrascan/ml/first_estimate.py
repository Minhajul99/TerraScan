"""Time to first estimate for the NL test fires (spec §5.5, §9.3, T-9.1, T-9.2).

    python -m terrascan.ml.first_estimate            # all test fires, about 10 min
    python -m terrascan.ml.first_estimate 2025_684   # some fires, only printed

For each fire: how many days after its first day did a satellite see at least half of it?
Radar needs a VV/VH pass. Optical needs a pass that is clear of clouds and smoke. The time a
scene needs to appear in the catalogue is not included.

Two moments count: the first look after the first day, when the fire may still grow, and the
first look after the last day, which shows the whole burn. A look on the first day itself may
be older than the fire, so it does not count.
"""

import argparse
import csv
from collections import Counter
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import shapely
from numpy.typing import NDArray
from rasterio.features import geometry_mask

from terrascan.labels.selection import perimeter_grid
from terrascan.pipeline import s2
from terrascan.pipeline.isolate import run_isolated
from terrascan.pipeline.source import PlanetaryComputerSource
from terrascan.pipeline.windows import POST_DAYS

ROOT = Path(__file__).resolve().parents[2]
LOOKS_FILE = ROOT / "data/interim/first_estimate.csv"
MIN_COVERAGE = 0.5  # spec §5.5
TIMEOUT_S = 300.0
WORKERS = 4


@dataclass(frozen=True)
class Look:
    """One pass of one satellite, and the share of the fire that it shows."""

    sensor: str  # "radar" or "optical"
    time: datetime
    coverage: float


@dataclass(frozen=True)
class FirstLook:
    """Days from the first day of the fire to the first look. None: no look in the window."""

    source_id: str
    start: date
    end: date
    area_ha: float
    radar: int | None  # after the first day
    optical: int | None
    radar_whole: int | None  # after the last day
    optical_whole: int | None


def share(usable: NDArray[np.bool_], inside: NDArray[np.bool_]) -> float:
    return float(usable[inside].mean())


def first_look(looks: Iterable[Look], start: date, after: date) -> int | None:
    """Days from start to the first look that is later than the day `after`."""
    days = [k.time.date() for k in looks if k.coverage >= MIN_COVERAGE and k.time.date() > after]
    return (min(days) - start).days if days else None


def middle(days: Sequence[int | None]) -> float | None:
    """The median. A fire without a look counts as later than all others."""
    if not days:
        raise ValueError("no fires")
    ordered = sorted(float("inf") if d is None else float(d) for d in days)
    half = len(ordered) // 2
    value = ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) / 2
    return None if value == float("inf") else value


def who_was_first(pairs: Iterable[tuple[int | None, int | None]]) -> str:
    """How often radar or optical came first. The pairs are (radar, optical)."""
    count = Counter[str]()
    for radar, optical in pairs:
        if radar is None and optical is None:
            count["neither"] += 1
        elif radar == optical:
            count["same"] += 1
        elif optical is None or (radar is not None and radar < optical):
            count["radar"] += 1
        else:
            count["optical"] += 1
    return (
        f"radar in {count['radar']} fires, optical in {count['optical']}, "
        f"both on the same day in {count['same']}, neither in {count['neither']}"
    )


def _words(days: float | None) -> str:
    return "none" if days is None else f"{days:g}"


def table_row(f: FirstLook) -> str:
    cells = [
        f"`{f.source_id}`",
        str(f.start),
        str((f.end - f.start).days),
        f"{f.area_ha / 100:.1f}",
    ]
    cells += [_words(d) for d in (f.radar, f.optical, f.radar_whole, f.optical_whole)]
    return f"| {' | '.join(cells)} |"


def find_looks(perimeter_wkb: bytes, start: date, end: date) -> list[Look]:
    """Every pass from the first day until POST_DAYS after the last one."""
    geobox, utm = perimeter_grid(shapely.from_wkb(perimeter_wkb))
    inside = ~geometry_mask([utm], geobox.shape, geobox.affine, all_touched=True)
    source = PlanetaryComputerSource(s2_bands=("B02",))
    last = end + timedelta(days=POST_DAYS)
    scenes = source.load_s2(geobox, start, last)
    usable = s2.clear_mask(scenes) & ~s2.smoke_mask(scenes)
    looks = [Look("optical", when, share(usable[n], inside)) for n, when in enumerate(scenes.times)]
    passes = source.load_s1(geobox, start, last)
    seen = np.logical_and.reduce([np.isfinite(v) for v in passes.bands.values()])
    looks += [Look("radar", when, share(seen[n], inside)) for n, when in enumerate(passes.times)]
    return sorted(looks, key=lambda k: k.time)


def report(fires: Sequence[FirstLook]) -> str:
    """The tables for docs/reviews/first-estimate.md."""
    columns = {
        "Radar, after the first day": [f.radar for f in fires],
        "Optical, after the first day": [f.optical for f in fires],
        "Radar, after the last day": [f.radar_whole for f in fires],
        "Optical, after the last day": [f.optical_whole for f in fires],
    }
    lines = ["| Days from the first day | Median | Earliest | Latest | Fires without a look |"]
    lines.append("|---|---|---|---|---|")
    for name, days in columns.items():
        found = [d for d in days if d is not None]
        ends = [str(min(found)), str(max(found))] if found else ["none", "none"]
        cells = [name, _words(middle(days)), *ends, f"{len(days) - len(found)} of {len(days)}"]
        lines.append(f"| {' | '.join(cells)} |")
    lines += [
        "",
        f"- First after the first day: {who_was_first([(f.radar, f.optical) for f in fires])}.",
        "- First after the last day: "
        f"{who_was_first([(f.radar_whole, f.optical_whole) for f in fires])}.",
    ]
    lines += [
        "",
        "| Fire | First day | Lasted (days) | Area (km²) | Radar | Optical "
        "| Radar, whole burn | Optical, whole burn |",
        "|---|---|---|---|---|---|---|---|",
        *map(table_row, fires),
    ]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network and database
    import tomllib

    from geoalchemy2.shape import to_shape
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from terrascan.db.engine import create_db_engine
    from terrascan.db.models import Fire
    from terrascan.labels.splits import SPLITS_FILE

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("fires", nargs="*", help="only these fire IDs")
    args = parser.parse_args(argv)
    test = tomllib.loads(SPLITS_FILE.read_text(encoding="utf-8"))["fires"]["test"]
    wanted = args.fires or test
    with Session(create_db_engine()) as session:
        rows = session.execute(
            select(Fire.source_id, Fire.start_date, Fire.end_date, Fire.area_ha, Fire.geom)
            .where(Fire.source == "nbac", Fire.source_id.in_(wanted))
            .order_by(Fire.start_date, Fire.source_id)
        ).all()
    if missing := set(wanted) - {r.source_id for r in rows}:
        raise SystemExit(f"not in the fires table: {sorted(missing)}")

    def looks_of(row: "tuple[str, date, date, float, object]") -> list[Look]:
        # Less detail is enough on a 100 m grid, and the perimeter is sent to another process.
        perimeter = shapely.make_valid(to_shape(row[4]).simplify(0.0002))  # type: ignore[arg-type]
        found = run_isolated(
            find_looks, shapely.to_wkb(perimeter), row[1], row[2], timeout_s=TIMEOUT_S
        )
        print(row[0], len(found), "looks", flush=True)
        return found

    with ThreadPoolExecutor(WORKERS) as pool:
        looks = list(pool.map(looks_of, [tuple(r) for r in rows]))
    fires = [
        FirstLook(
            r.source_id, r.start_date, r.end_date, r.area_ha,
            *(
                first_look([k for k in found if k.sensor == sensor], r.start_date, after)
                for after in (r.start_date, r.end_date)
                for sensor in ("radar", "optical")
            ),
        )
        for r, found in zip(rows, looks, strict=True)
    ]  # fmt: skip
    text = report(fires)
    print(text)
    if args.fires:
        for r, found in zip(rows, looks, strict=True):
            for k in found:
                print(r.source_id, k.sensor, k.time.isoformat()[:16], round(k.coverage, 3))
        return
    LOOKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOOKS_FILE.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["source_id", "sensor", "time", "coverage"])
        for r, found in zip(rows, looks, strict=True):
            writer.writerows(
                [r.source_id, k.sensor, k.time.isoformat(), round(k.coverage, 4)] for k in found
            )


if __name__ == "__main__":  # pragma: no cover
    main()
