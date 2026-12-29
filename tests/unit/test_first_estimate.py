"""Time to first estimate (spec §5.5, §9.3)."""

from datetime import UTC, date, datetime

import numpy as np
import pytest

from terrascan.ml.first_estimate import (
    FirstLook,
    Look,
    first_look,
    middle,
    share,
    table_row,
    who_was_first,
)

START, END = date(2025, 8, 3), date(2025, 8, 25)


def look(day: int, coverage: float) -> Look:
    return Look("radar", datetime(2025, 8, day, 10, tzinfo=UTC), coverage)


def test_the_first_look_needs_half_of_the_fire() -> None:
    looks = [look(5, 0.49), look(8, 0.5), look(9, 1.0)]
    assert first_look(looks, START, after=START) == 5


def test_looks_need_no_order() -> None:
    assert first_look([look(20, 1.0), look(6, 1.0)], START, after=START) == 3


def test_a_look_on_the_first_day_may_show_the_ground_before_the_fire() -> None:
    assert first_look([look(3, 1.0), look(15, 1.0)], START, after=START) == 12


def test_after_the_last_day_the_days_still_count_from_the_start() -> None:
    assert first_look([look(15, 1.0), look(25, 1.0), look(27, 1.0)], START, after=END) == 24


def test_no_look_is_none_and_not_zero() -> None:
    assert first_look([look(5, 0.2)], START, after=START) is None


def test_share_counts_only_pixels_of_the_fire() -> None:
    inside = np.array([[True, True], [False, False]])
    assert share(np.array([[True, False], [True, True]]), inside) == 0.5


def test_the_middle_counts_a_missing_look_as_late() -> None:
    assert middle([2, None, 4]) == 4
    assert middle([2, 3, None, None]) is None
    assert middle([1, 2]) == 1.5
    with pytest.raises(ValueError, match="no fires"):
        middle([])


def test_a_table_row_says_none_in_words() -> None:
    row = table_row(FirstLook("2025_684", START, END, 9542, 12, None, 24, 26))
    assert row == "| `2025_684` | 2025-08-03 | 22 | 95.4 | 12 | none | 24 | 26 |"


def test_a_fire_without_any_look_is_not_a_tie() -> None:
    pairs = [(1, 2), (3, None), (5, 4), (None, 9), (7, 7), (None, None)]
    assert who_was_first(pairs) == (
        "radar in 2 fires, optical in 2, both on the same day in 1, neither in 1"
    )
