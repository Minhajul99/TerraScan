"""Fire selection rules (ADR 0017). No network and no database."""

import csv
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pytest
import shapely
from shapely.geometry import box

from terrascan.labels import selection as sel
from terrascan.pipeline.s2 import S2Stack
from terrascan.pipeline.windows import fire_windows

TODAY = date(2026, 12, 20)
CLEAR = sel.Check(0.9, 0.9, 0.9)
FIRE = sel.Candidate(
    "2023_1", 2023, "Boreal Shield", 500.0, date(2023, 7, 1), date(2023, 7, 20), False, False
)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({}, None),
        ({"start": None}, "missing_date"),
        ({"end": None}, "missing_date"),
        ({"dates_disagree": True}, "dates_disagree"),
        ({"dates_disagree": True, "source_id": "2025_684"}, None),
        ({"end": date(2023, 9, 15)}, "summer"),
        ({"end": date(2023, 9, 16)}, "post_not_summer"),
        ({"start": date(2026, 7, 1), "end": date(2026, 7, 9)}, "next_summer_not_over"),
    ],
)
def test_date_problem(change: dict[str, object], problem: str | None) -> None:
    got = sel.date_problem(replace(FIRE, **change), TODAY)  # type: ignore[arg-type]
    assert got == (None if problem == "summer" else problem)


@pytest.mark.parametrize(
    ("check", "problem"),
    [
        (CLEAR, None),
        (sel.Check(0.70, 0.70, 0.70), None),
        (sel.Check(0.69), "post_not_clear"),
        (sel.Check(0.9, 0.1), "pre_not_clear"),
        (sel.Check(0.9, 0.9, 0.5), "extended_not_clear"),
        (sel.Check(error="boom"), "check_failed"),
    ],
)
def test_check_problem(check: sel.Check, problem: str | None) -> None:
    assert check.problem == problem


def test_quotas_give_the_rest_of_a_small_ecozone_to_the_others() -> None:
    assert sel.quotas({"a": 100, "b": 100, "c": 4}, 30) == {"a": 13, "b": 13, "c": 4}
    assert sel.quotas({"a": 2, "b": 1}, 30) == {"a": 2, "b": 1}
    assert sum(sel.quotas({"a": 9, "b": 9, "c": 9}, 10).values()) == 10
    assert sel.quotas({}, 30) == {}


def make_fires() -> list[sel.Candidate]:
    fires = [replace(FIRE, source_id=f"2023_{n}", ecozone="Big") for n in range(50)]
    fires += [replace(FIRE, source_id=f"2023_{n}", ecozone="Small") for n in range(50, 54)]
    fires += [replace(FIRE, source_id=f"2023_{n}", in_nl=True) for n in range(60, 65)]
    return [*fires, replace(FIRE, source_id="2023_99", end=None)]


def test_select_fills_the_target_and_checks_every_nl_fire() -> None:
    asked: list[str] = []

    def check(batch: list[sel.Candidate]) -> dict[str, sel.Check]:
        asked.extend(f.source_id for f in batch)
        # Every third fire is cloudy.
        return {f.source_id: CLEAR if int(f.source_id[5:]) % 3 else sel.Check(0.2) for f in batch}

    fires = make_fires()
    got = sel.select(fires, check, TODAY, target=12)
    chosen = {f for f in fires if f.source_id in got.checks.keys() - got.problems.keys()}
    assert sum(not f.in_nl for f in chosen) == 12
    assert {f.source_id for f in fires if f.in_nl} <= got.checks.keys()
    assert got.problems["2023_99"] == "missing_date"
    assert len(asked) == len(set(asked))
    again = sel.select(list(reversed(fires)), check, TODAY, target=12)
    assert again.problems == got.problems
    assert again.checks == got.checks


def test_write_selection(tmp_path: Path) -> None:
    fires = [replace(FIRE, source_id=f"2023_{n}") for n in (10, 9, 8)]
    result = sel.Selection(
        {"2023_9": CLEAR, "2023_8": sel.Check(0.2)}, {"2023_8": "post_not_clear"}
    )
    path = tmp_path / "fires.csv"
    sel.write_selection(path, fires, result)
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert [(r["source_id"], r["status"], r["reason"]) for r in rows] == [
        ("2023_8", "dropped", "post_not_clear"),
        ("2023_9", "selected", ""),
        ("2023_10", "not_sampled", ""),
    ]


class FakeSource:
    """One scene per window. Windows that start in cloudy_months are fully cloudy."""

    cloudy_months: tuple[tuple[int, int], ...] = ()
    b02 = 300

    def __init__(self, s2_bands: tuple[str, ...]) -> None:
        assert s2_bands == ("B02",)

    def load_s2(self, geobox: object, start: date, end: date) -> S2Stack:
        shape = (1, *geobox.shape)  # type: ignore[attr-defined]
        cloudy = (start.year, start.month) in self.cloudy_months
        return S2Stack(
            {"B02": np.full(shape, self.b02, np.uint16)},
            np.full(shape, 9 if cloudy else 4, np.uint8),
            np.zeros(1, np.uint16),
            (datetime(start.year, start.month, start.day, tzinfo=UTC),),
        )


PERIMETER = shapely.to_wkb(box(-53.2, 47.8, -53.1, 47.9))
WINDOWS = fire_windows(date(2025, 8, 3), date(2025, 8, 25))


@pytest.mark.parametrize(
    ("cloudy", "b02", "expected"),
    [
        ((), 300, sel.Check(1.0, 1.0, 1.0, False)),
        (((2025, 8),), 300, sel.Check(0.0)),
        (((2025, 6),), 300, sel.Check(1.0, 1.0, 1.0, True)),
        (((2025, 6), (2024, 6)), 300, sel.Check(1.0, 0.0, None, True)),
        ((), 1500, sel.Check(0.0)),  # smoke
    ],
)
def test_check_images(
    monkeypatch: pytest.MonkeyPatch,
    cloudy: tuple[tuple[int, int], ...],
    b02: int,
    expected: sel.Check,
) -> None:
    monkeypatch.setattr(sel, "PlanetaryComputerSource", FakeSource)
    monkeypatch.setattr(FakeSource, "cloudy_months", cloudy)
    monkeypatch.setattr(FakeSource, "b02", b02)
    assert sel.check_images(PERIMETER, WINDOWS) == expected


def test_a_stopped_run_can_continue(tmp_path: Path) -> None:
    path = tmp_path / "checks.jsonl"
    assert sel.read_checks(path) == {}
    checks = {"2023_1": CLEAR, "2023_2": sel.Check(0.2)}
    path.write_text("".join(sel.check_line(i, c) for i, c in checks.items()), encoding="utf-8")
    assert sel.read_checks(path) == checks
