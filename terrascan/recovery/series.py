"""Add up the tiles of a recovery job (spec §8.4, ADR 0024)."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np

MIN_CONTROL_PX = 100  # 1 ha of forest, below it there is nothing to compare with
MIN_CONTROL_NBR = 0.1  # forest is far above this. Near 0 the index would mean nothing.
CONTROL = "0"

TileSums = Sequence[tuple[int, dict[str, Any]]]  # year and job_tiles.stats


@dataclass(frozen=True)
class YearClass:
    """One row of the recovery table."""

    year: int
    severity_class: int
    ndvi_mean: float | None
    nbr_mean: float | None
    control_nbr_mean: float | None
    valid_fraction: float


def add_up(sums: TileSums) -> list[YearClass]:
    """Means per year and class over all tiles. None where no pixel was clear."""
    totals: dict[tuple[int, str], np.ndarray[Any, np.dtype[np.float64]]] = defaultdict(
        lambda: np.zeros(4)
    )
    for year, stats in sums:
        for group, values in stats["groups"].items():
            totals[year, group] += values
    rows = []
    for (year, group), (pixels, valid, ndvi, nbr) in sorted(totals.items()):
        if group == CONTROL:
            continue
        control = totals.get((year, CONTROL), np.zeros(4))
        rows.append(
            YearClass(
                year,
                int(group),
                float(ndvi / valid) if valid else None,
                float(nbr / valid) if valid else None,
                float(control[3] / control[1]) if control[1] >= MIN_CONTROL_PX else None,
                float(valid / pixels),
            )
        )
    return rows


def recovery_index(nbr_mean: float | None, control_nbr_mean: float | None) -> float | None:
    """Mean NBR of the burned class over that of the control forest. 1 means recovered."""
    if nbr_mean is None or control_nbr_mean is None or control_nbr_mean < MIN_CONTROL_NBR:
        return None
    return nbr_mean / control_nbr_mean


def newest_image(sums: TileSums) -> date | None:
    days = [date.fromisoformat(s["newest"]) for _, s in sums if s["newest"]]
    return max(days, default=None)
