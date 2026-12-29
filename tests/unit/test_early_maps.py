"""How good the first maps of a fire are (T-9.1)."""

from datetime import date

import numpy as np

from terrascan.ml.early_maps import KINGSTON_MOMENTS, as_burned, summary_row
from terrascan.ml.metrics import Confusion


def test_every_burned_class_counts_as_burned() -> None:
    classes = np.array([0, 1, 2, 3, 4, 5], np.uint8)
    assert as_burned(classes).tolist() == [0, 1, 2, 2, 2, 2]


def test_the_row_tells_misses_and_false_alarms_apart() -> None:
    scores = Confusion(2)
    #                     found     missed  no image  false alarm  right
    label = np.array([2, 2, 2, 2, 1, 1])
    prediction = np.array([2, 2, 1, 0, 2, 1])
    scores.add(label, prediction)
    row = summary_row("Day 12", "radar", scores)
    # 5 of 6 pixels mapped, 2 of 4 burned ones found, 2 of 3 marked ones right, 2 / 5 overlap
    assert row == "| Day 12 | radar | 83% | 50% | 67% | 0.40 |"


def test_no_image_at_all_is_not_a_score() -> None:
    scores = Confusion(2)
    scores.add(np.array([2, 1]), np.array([0, 0]))
    assert (
        summary_row("Day 12", "optical", scores) == "| Day 12 | optical | 0% | none | none | none |"
    )


def test_the_moments_start_after_the_first_day_and_go_forward() -> None:
    windows = [window for _, window in KINGSTON_MOMENTS]
    assert all(date(2025, 8, 3) < w.start <= w.end for w in windows)
    assert [w.end for w in windows] == sorted(w.end for w in windows)
