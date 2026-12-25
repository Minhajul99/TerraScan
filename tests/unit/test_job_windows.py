"""Window rules and suggestions for a job (spec §5.1)."""

from datetime import date, timedelta

import pytest

from terrascan.api.errors import ApiError
from terrascan.api.windows import check_windows, review, suggest
from terrascan.pipeline.windows import Window

START = date(2025, 8, 3)
TODAY = date(2025, 12, 1)
PRE = Window(date(2025, 6, 19), date(2025, 8, 2))
POST = Window(date(2025, 8, 20), date(2025, 9, 19))


def days(start: date, count: int) -> Window:
    return Window(start, start + timedelta(days=count - 1))


def test_good_windows_pass() -> None:
    check_windows(START, PRE, POST, TODAY)
    check_windows(START, days(date(2025, 7, 1), 5), days(START, 60), TODAY)
    check_windows(START, Window(date(2024, 8, 20), date(2024, 9, 19)), POST, TODAY)


@pytest.mark.parametrize(
    ("pre", "post"),
    [
        (days(date(2025, 7, 1), 4), POST),  # under 5 days
        (days(date(2025, 6, 1), 61), POST),  # over 60 days
        (PRE, days(date(2025, 8, 20), 4)),
        (PRE, days(date(2025, 8, 20), 61)),
        (Window(date(2025, 7, 1), date(2025, 6, 1)), POST),  # ends before it starts
        (Window(date(2025, 6, 19), START), POST),  # pre holds the first fire day
        (PRE, Window(date(2025, 8, 2), date(2025, 8, 20))),  # post starts before the fire
        (PRE, Window(date(2025, 11, 20), date(2025, 12, 2))),  # ends in the future
        (days(date(2017, 3, 20), 30), POST),  # before Sentinel-2 L2A
    ],
)
def test_bad_window(pre: Window, post: Window) -> None:
    with pytest.raises(ApiError) as caught:
        check_windows(START, pre, post, TODAY)
    assert (caught.value.status, caught.value.error.code) == (422, "bad_window")


def test_a_fire_in_the_future_is_refused() -> None:
    with pytest.raises(ApiError, match="future"):
        suggest(date(2025, 12, 2), None, TODAY)
    with pytest.raises(ApiError, match="end"):
        suggest(START, date(2025, 8, 1), TODAY)


def test_suggestion_while_the_fire_is_active() -> None:
    found = suggest(START, None, date(2025, 8, 30))
    assert found.pre == Window(date(2025, 6, 19), date(2025, 8, 2))
    assert found.post == Window(date(2025, 8, 10), date(2025, 8, 30))
    assert not found.season_mismatch
    assert found.warnings == []


def test_a_young_fire_starts_on_its_first_day_and_says_it_is_too_early() -> None:
    found = suggest(START, None, date(2025, 8, 6))
    assert found.post == Window(START, date(2025, 8, 6))
    assert found.warnings == ["post_too_short"]
    assert suggest(START, None, date(2025, 8, 7)).warnings == []  # 5 days


def test_suggestion_after_the_fire() -> None:
    assert suggest(START, date(2025, 8, 25), TODAY).post == Window(
        date(2025, 8, 25), date(2025, 9, 24)
    )
    # Not past today.
    assert suggest(START, date(2025, 8, 25), date(2025, 9, 1)).post.end == date(2025, 9, 1)


def test_different_seasons_offer_the_previous_year() -> None:
    found = suggest(date(2025, 6, 10), date(2025, 6, 20), TODAY)
    assert found.pre == Window(date(2025, 4, 26), date(2025, 6, 9))  # middle in May
    assert found.season_mismatch
    assert found.pre_previous_year == Window(date(2024, 6, 20), date(2024, 7, 20))
    same = suggest(START, date(2025, 8, 25), TODAY)
    assert same.pre_previous_year is None


def test_the_users_own_windows_get_the_same_season_rule() -> None:
    fine = review(START, PRE, POST, TODAY)
    assert (fine.pre, fine.post) == (PRE, POST)
    assert (fine.season_mismatch, fine.pre_previous_year, fine.warnings) == (False, None, [])

    late = days(date(2025, 10, 1), 20)
    autumn = review(START, PRE, late, TODAY)
    assert autumn.season_mismatch
    assert autumn.pre_previous_year == Window(date(2024, 10, 1), date(2024, 10, 20))
    # Taking the offer solves it.
    assert autumn.pre_previous_year is not None
    assert not review(START, autumn.pre_previous_year, late, TODAY).season_mismatch

    winter = review(START, PRE, days(date(2025, 11, 5), 10), TODAY)
    assert winter.warnings == ["winter"]


def test_the_users_own_windows_must_follow_the_rules() -> None:
    with pytest.raises(ApiError) as caught:
        review(START, PRE, days(date(2025, 8, 20), 61), TODAY)
    assert caught.value.error.code == "bad_window"
    assert caught.value.error.details == {"window": "post"}


def test_messages_do_not_use_our_own_words() -> None:
    """The web app shows them. Its fields are called before and after the fire."""
    for pre, post in ((days(START, 9), POST), (PRE, days(START, 3)), (PRE, days(TODAY, 9))):
        with pytest.raises(ApiError) as caught:
            check_windows(START, pre, post, TODAY)
        assert "pre window" not in caught.value.error.message
        assert "post window" not in caught.value.error.message


def test_the_offered_window_is_always_before_the_fire() -> None:
    """Without an end date the post window can be more than a year after the start."""
    found = suggest(START, None, date(2026, 12, 24))
    assert found.season_mismatch
    assert found.pre_previous_year == Window(date(2024, 12, 4), date(2024, 12, 24))


def test_leap_day_moves_to_28_february() -> None:
    found = suggest(date(2024, 2, 1), date(2024, 2, 29), TODAY)
    assert "winter" in found.warnings


@pytest.mark.parametrize(
    ("start", "end", "winter"),
    [
        (date(2025, 8, 3), date(2025, 8, 25), False),
        (date(2025, 8, 3), date(2025, 10, 20), True),  # post middle is 4 November
        (date(2025, 5, 3), date(2025, 5, 10), True),  # pre middle is in April
    ],
)
def test_winter_warning(start: date, end: date, winter: bool) -> None:
    assert ("winter" in suggest(start, end, TODAY).warnings) == winter


def test_a_fire_before_the_archive_has_no_suggestion() -> None:
    with pytest.raises(ApiError) as caught:
        suggest(date(2017, 5, 1), date(2017, 5, 20), TODAY)
    assert caught.value.error.code == "bad_window"
