"""Date windows and the season rule (spec §5.1)."""

from datetime import date

import pytest

from terrascan.pipeline.windows import Window, fire_windows, previous_year, season


@pytest.mark.parametrize(
    ("month", "expected"),
    [(1, "winter"), (4, "winter"), (5, "spring"), (6, "summer"), (9, "summer"), (10, "autumn"),
     (11, "winter")],
)  # fmt: skip
def test_season(month: int, expected: str) -> None:
    assert season(date(2025, month, 15)) == expected


def test_kingston_windows() -> None:
    got = fire_windows(date(2025, 8, 3), date(2025, 8, 25))
    assert got.pre == Window(date(2025, 6, 19), date(2025, 8, 2))
    assert got.post == Window(date(2025, 8, 25), date(2025, 9, 24))
    assert got.extended == Window(date(2026, 6, 15), date(2026, 9, 15))
    assert not got.pre_shifted


def test_a_spring_fire_is_compared_with_the_previous_summer() -> None:
    got = fire_windows(date(2025, 5, 20), date(2025, 6, 10))
    assert got.post == Window(date(2025, 6, 10), date(2025, 7, 10))
    assert got.pre == Window(date(2024, 6, 10), date(2024, 7, 10))
    assert got.pre_shifted


def test_previous_year_of_a_leap_day() -> None:
    window = previous_year(Window(date(2024, 2, 29), date(2024, 3, 5)))
    assert window == Window(date(2023, 2, 28), date(2023, 3, 5))
