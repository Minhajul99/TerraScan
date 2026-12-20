"""Choose the fires for the dataset (spec §6.2, ADR 0017).

    python -m terrascan.labels.selection

Reads the fires table, checks the Sentinel-2 images of sampled fires through Planetary
Computer, and writes every candidate with its result to config/fire_selection.csv.
Finished checks are kept in data/interim/, so a stopped run continues where it was.
"""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import shapely
from odc.geo.geobox import GeoBox
from pyproj import Transformer
from rasterio.features import geometry_mask  # type: ignore[import-untyped]
from shapely.geometry.base import BaseGeometry

from terrascan.grid.region import nl_region
from terrascan.grid.tiling import utm_epsg
from terrascan.pipeline import s2
from terrascan.pipeline.isolate import IsolatedTimeoutError, run_isolated
from terrascan.pipeline.source import PlanetaryComputerSource, hide_signatures
from terrascan.pipeline.windows import FireWindows, Window, fire_windows, previous_year, season

ROOT = Path(__file__).resolve().parents[2]
SELECTION_FILE = ROOT / "config" / "fire_selection.csv"
CHECKS_FILE = ROOT / "data" / "interim" / "selection_checks.jsonl"

MIN_AREA_HA = 100.0  # 1 km²
MAX_AREA_HA = 200_000.0  # 2,000 km²
MIN_VALID = 0.70
TARGET_FIRES = 330  # outside NL
SEED = "terrascan-v1"

# A coarse grid is enough to count clear pixels, and it reads the small image overviews.
CHECK_RESOLUTION_M = 100
CHECK_TIMEOUT_S = 240.0
WORKERS = 4

# Fires with dates_disagree whose dates were checked by hand.
REVIEWED_DATES = frozenset({"2025_684"})  # Kingston: CNFDB is right, NBAC includes a May fire


@dataclass(frozen=True)
class Candidate:
    """One NBAC fire."""

    source_id: str
    year: int
    ecozone: str
    area_ha: float
    start: date | None
    end: date | None
    dates_disagree: bool
    in_nl: bool


@dataclass(frozen=True)
class Check:
    """Share of the fire with a clear, smoke-free view in each window. None: not looked at."""

    post: float | None = None
    pre: float | None = None
    extended: float | None = None
    pre_previous_year: bool = False
    error: str | None = None

    @property
    def problem(self) -> str | None:
        """Why the fire cannot be used, or None."""
        if self.error:
            return "check_failed"
        for name in ("post", "pre", "extended"):
            share = getattr(self, name)
            if share is None or share < MIN_VALID:
                return f"{name}_not_clear"
        return None


@dataclass
class Selection:
    """Result per source_id. problems also holds the reasons from before the image check."""

    checks: dict[str, Check] = field(default_factory=dict)
    problems: dict[str, str] = field(default_factory=dict)


def date_problem(fire: Candidate, today: date) -> str | None:
    """Reason to drop a fire without looking at images, or None."""
    if fire.start is None or fire.end is None:
        return "missing_date"
    if fire.dates_disagree and fire.source_id not in REVIEWED_DATES:
        return "dates_disagree"
    windows = fire_windows(fire.start, fire.end)
    if season(windows.post.middle) != "summer":
        return "post_not_summer"
    if windows.extended.end >= today:
        return "next_summer_not_over"
    return None


def sample_order(source_id: str) -> str:
    """Sort key for a random order that stays the same when fires are added or removed."""
    return hashlib.sha256(f"{SEED}:{source_id}".encode()).hexdigest()


def quotas(capacity: Mapping[str, int], target: int) -> dict[str, int]:
    """Share target evenly over the ecozones. What a small ecozone cannot fill goes to the rest."""
    quota = dict.fromkeys(capacity, 0)
    left = min(target, sum(capacity.values()))
    while left:
        unfilled = sorted(zone for zone in capacity if quota[zone] < capacity[zone])
        share = max(left // len(unfilled), 1)
        for zone in unfilled[:left]:
            added = min(share, capacity[zone] - quota[zone])
            quota[zone] += added
            left -= added
    return quota


def select(
    fires: Sequence[Candidate],
    check: Callable[[list[Candidate]], dict[str, Check]],
    today: date,
    target: int = TARGET_FIRES,
) -> Selection:
    """Check every usable NL fire, and other fires until each ecozone has its share.

    check gets a list of fires and may work on them in parallel. It is called in rounds, and
    each round has only as many fires as are still missing, so the result does not depend on
    which check ends first.
    """
    result = Selection()
    queue: dict[str, list[Candidate]] = defaultdict(list)
    nl = []
    for fire in sorted(fires, key=lambda f: sample_order(f.source_id)):
        problem = date_problem(fire, today)
        if problem:
            result.problems[fire.source_id] = problem
        elif fire.in_nl:
            nl.append(fire)
        else:
            queue[fire.ecozone].append(fire)

    good: Counter[str] = Counter()
    batch = nl
    while True:
        for source_id, outcome in check(batch).items():
            result.checks[source_id] = outcome
            if outcome.problem:
                result.problems[source_id] = outcome.problem
        good.update(f.ecozone for f in batch if not f.in_nl and f.source_id not in result.problems)
        quota = quotas({zone: good[zone] + len(rest) for zone, rest in queue.items()}, target)
        batch = []
        for zone, rest in queue.items():
            missing = max(quota[zone] - good[zone], 0)
            batch += rest[:missing]
            queue[zone] = rest[missing:]
        if not batch:
            return result


def perimeter_grid(perimeter: BaseGeometry) -> tuple[GeoBox, BaseGeometry]:
    """Coarse UTM grid around a lon/lat perimeter, and the perimeter in that UTM zone."""
    centre = perimeter.centroid
    epsg = utm_epsg(centre.x, centre.y)
    to_utm = Transformer.from_crs(4326, epsg, always_xy=True)
    utm = shapely.transform(
        perimeter, lambda xy: np.column_stack(to_utm.transform(xy[:, 0], xy[:, 1]))
    )
    return GeoBox.from_bbox(utm.bounds, crs=f"EPSG:{epsg}", resolution=CHECK_RESOLUTION_M), utm


def check_images(perimeter_wkb: bytes, windows: FireWindows) -> Check:
    """Clear share of the fire in each window. Stops at the first window that fails."""
    geobox, utm = perimeter_grid(shapely.from_wkb(perimeter_wkb))
    inside = ~geometry_mask([utm], geobox.shape, geobox.affine, all_touched=True)
    source = PlanetaryComputerSource(s2_bands=("B02",))

    def clear_share(window: Window) -> float:
        view = s2.composite(source.load_s2(geobox, window.start, window.end))
        usable = (view.obs_count > 0) & ~view.smoke_suspect
        return round(float(usable[inside].mean()), 4)

    post = clear_share(windows.post)
    if post < MIN_VALID:
        return Check(post)
    pre, shifted = clear_share(windows.pre), windows.pre_shifted
    if pre < MIN_VALID and not shifted:  # the fallback of spec §5.1
        pre, shifted = clear_share(previous_year(windows.pre)), True
    if pre < MIN_VALID:
        return Check(post, pre, pre_previous_year=shifted)
    return Check(post, pre, clear_share(windows.extended), shifted)


def check_line(source_id: str, check: Check) -> str:
    """One line of the log that lets a stopped run continue."""
    return json.dumps({"source_id": source_id} | vars(check)) + "\n"


def read_checks(path: Path) -> dict[str, Check]:
    """The checks that earlier runs finished, by fire."""
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            source_id = record.pop("source_id")
            done[source_id] = Check(**record)
    return done


def write_selection(path: Path, fires: Sequence[Candidate], result: Selection) -> None:
    """One row per candidate. status is selected, dropped or not_sampled."""
    columns = [
        "source_id", "year", "ecozone", "in_nl", "area_ha", "status", "reason",
        "pre_clear", "post_clear", "extended_clear", "pre_previous_year",
    ]  # fmt: skip
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(columns)
        for fire in sorted(fires, key=lambda f: (f.year, int(f.source_id.split("_")[1]))):
            check = result.checks.get(fire.source_id)
            problem = result.problems.get(fire.source_id)
            status = "dropped" if problem else "selected" if check else "not_sampled"
            shares = [check.pre, check.post, check.extended] if check else [None] * 3
            writer.writerow(
                [
                    fire.source_id, fire.year, fire.ecozone, int(fire.in_nl),
                    round(fire.area_ha), status, problem, *shares,
                    int(check.pre_previous_year) if check else None,
                ]
            )  # fmt: skip


def main(argv: Sequence[str] | None = None) -> None:  # pragma: no cover - network and database
    from geoalchemy2.shape import to_shape
    from sqlalchemy import select as sql_select
    from sqlalchemy.orm import Session

    from terrascan.db.engine import create_db_engine
    from terrascan.db.models import Fire

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--target", type=int, default=TARGET_FIRES)
    parser.add_argument("--workers", type=int, default=WORKERS)
    args = parser.parse_args(argv)

    nl = nl_region()
    engine = create_db_engine()
    with Session(engine) as session:
        query = sql_select(
            Fire.source_id, Fire.year, Fire.ecozone, Fire.area_ha, Fire.start_date, Fire.end_date,
            Fire.dates_disagree, Fire.geom.ST_Centroid().label("centre"),
        ).where(Fire.source == "nbac", Fire.area_ha.between(MIN_AREA_HA, MAX_AREA_HA))  # fmt: skip
        fires = [
            Candidate(
                r.source_id, r.year, r.ecozone, r.area_ha, r.start_date, r.end_date,
                r.dates_disagree, nl.contains(to_shape(r.centre)),
            )
            for r in session.execute(query)
        ]  # fmt: skip

    CHECKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    done = read_checks(CHECKS_FILE)

    def check_one(fire: Candidate) -> Check:
        assert fire.start is not None and fire.end is not None  # noqa: S101 - see date_problem
        with Session(engine) as session:
            stored = session.execute(
                sql_select(Fire.geom).where(Fire.source == "nbac", Fire.source_id == fire.source_id)
            ).scalar_one()
        # Less detail is enough on a 100 m grid, and the perimeter is sent to another process.
        perimeter = shapely.make_valid(to_shape(stored).simplify(0.0002))
        try:
            return run_isolated(
                check_images,
                shapely.to_wkb(perimeter),
                fire_windows(fire.start, fire.end),
                timeout_s=CHECK_TIMEOUT_S,
            )
        except (IsolatedTimeoutError, RuntimeError) as error:
            return Check(error=f"{type(error).__name__}: {hide_signatures(str(error))[:200]}")

    def check_batch(batch: list[Candidate]) -> dict[str, Check]:
        todo = [f for f in batch if f.source_id not in done]
        print(f"round: {len(batch)} fires, {len(batch) - len(todo)} already checked", flush=True)
        with ThreadPoolExecutor(args.workers) as pool, CHECKS_FILE.open("a") as log:
            for fire, outcome in zip(todo, pool.map(check_one, todo), strict=True):
                done[fire.source_id] = outcome
                if outcome.error is None:  # failures are tried again in the next run
                    log.write(check_line(fire.source_id, outcome))
                    log.flush()
                print(fire.source_id, outcome.problem or "ok", outcome.error or "", flush=True)
        return {f.source_id: done[f.source_id] for f in batch}

    result = select(fires, check_batch, date.today(), args.target)
    write_selection(SELECTION_FILE, fires, result)
    selected = [f for f in fires if f.source_id in result.checks.keys() - result.problems.keys()]
    print("selected", len(selected), "of them in NL", sum(f.in_nl for f in selected))
    print("dropped", dict(Counter(result.problems.values())))


if __name__ == "__main__":  # pragma: no cover
    main()
