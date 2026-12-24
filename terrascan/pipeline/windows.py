"""Image date windows and the season rule (spec §5.1). Pure functions."""

from dataclasses import dataclass
from datetime import date, timedelta

PRE_DAYS = 45
POST_DAYS = 30


@dataclass(frozen=True)
class Window:
    """A date window, both days included."""

    start: date
    end: date

    @property
    def middle(self) -> date:
        return self.start + (self.end - self.start) // 2


@dataclass(frozen=True)
class FireWindows:
    """The three windows of one fire. pre_shifted: pre is from the previous year."""

    pre: Window
    post: Window
    extended: Window
    pre_shifted: bool


def season(day: date) -> str:
    """Season by month: winter is Nov-Apr, spring May, summer Jun-Sep and autumn Oct."""
    if day.month == 5:
        return "spring"
    if 6 <= day.month <= 9:
        return "summer"
    return "autumn" if day.month == 10 else "winter"


def previous_year(window: Window) -> Window:
    """The same dates one year earlier. 29 February becomes 28 February."""

    def shift(day: date) -> date:
        last_day = 28 if (day.month, day.day) == (2, 29) else day.day
        return date(day.year - 1, day.month, last_day)

    return Window(shift(window.start), shift(window.end))


def summer(year: int) -> Window:
    """The growing season: 15 June to 15 September."""
    return Window(date(year, 6, 15), date(year, 9, 15))


def extended_window(fire_year: int) -> Window:
    """The next growing season, used for labels only (ADR 0011)."""
    return summer(fire_year + 1)


def fire_windows(start: date, end: date) -> FireWindows:
    """Windows for a fire that is over. A window's season is the season of its middle day.

    When pre and post are in different seasons, pre becomes the post dates one year earlier,
    so both show the plants in the same state.
    """
    pre = Window(start - timedelta(days=PRE_DAYS), start - timedelta(days=1))
    post = Window(end, end + timedelta(days=POST_DAYS))
    shifted = season(pre.middle) != season(post.middle)
    if shifted:
        pre = previous_year(post)
    return FireWindows(pre, post, extended_window(end.year), shifted)
