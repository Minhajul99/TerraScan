from datetime import date

import numpy as np
import pytest

from terrascan.labels.handcheck_page import (
    TEMPLATE,
    VIEW_PX,
    centred,
    parse_photo_date,
    photo_age,
    stretch,
)

HALO = VIEW_PX // 2


@pytest.mark.parametrize(("row", "col"), [(0, 0), (255, 255), (100, 7)])
def test_the_place_is_in_the_middle_also_at_the_edge_of_a_tile(row: int, col: int) -> None:
    size = 256 + 2 * HALO
    image = np.zeros((size, size, 3), np.float32)
    image[row + HALO, col + HALO] = 1
    view = centred(image, row, col, HALO)
    assert view.shape == (VIEW_PX, VIEW_PX, 3)
    assert view[HALO, HALO, 0] == 1


def test_a_halo_that_is_too_small_is_refused() -> None:
    with pytest.raises(ValueError, match="halo"):
        centred(np.zeros((300, 300, 3), np.float32), 0, 0, HALO - 1)


def test_ground_that_did_not_change_looks_the_same_in_both_images() -> None:
    before = np.random.default_rng(1).uniform(0.05, 0.3, (64, 64, 3)).astype(np.float32)
    after = before.copy()
    after[:10] = 0.02
    shown_before, shown_after = stretch(before, after)
    assert np.array_equal(shown_before[10:], shown_after[10:])
    assert shown_after[:10].mean() < shown_before[:10].mean()


def test_an_image_without_data_is_black() -> None:
    empty = np.full((64, 64, 3), np.nan, np.float32)
    assert all(image.max() == 0 for image in stretch(empty, empty))


@pytest.mark.parametrize(
    ("taken", "age"),
    [
        (date(2025, 7, 14), "before the fire"),
        (date(2025, 9, 1), "in the year of the fire"),
        (date(2026, 7, 1), "after the fire"),
        (None, "date unknown"),
    ],
)
def test_the_photo_is_before_or_after_the_fire(taken: date | None, age: str) -> None:
    assert photo_age(taken, date(2025, 8, 2), date(2026, 6, 15)) == age


def test_the_date_of_the_photo_is_read() -> None:
    known = {"attributes": {"DATE (YYYYMMDD)": "20250714"}}
    assert parse_photo_date({"results": [{"attributes": {}}, known]}) == date(2025, 7, 14)
    assert parse_photo_date({"results": [{"attributes": {"DATE (YYYYMMDD)": "Null"}}]}) is None
    assert parse_photo_date({"error": "busy"}) is None


def test_the_page_has_room_for_the_places() -> None:
    assert TEMPLATE.read_text(encoding="utf-8").count("/*PLACES*/[]") == 1
