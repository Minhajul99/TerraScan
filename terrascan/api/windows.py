"""Date windows of a job: the rules and the suggestion (spec §5.1)."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, model_validator

from terrascan.api.area import AreaGeometry, check_area
from terrascan.api.auth import SignedIn
from terrascan.api.errors import ApiError
from terrascan.pipeline.windows import POST_DAYS, PRE_DAYS, Window, previous_year, season

MIN_DAYS, MAX_DAYS = 5, 60  # first and last day included
FIRST_DAY = date(2017, 4, 1)  # spec §2
ACTIVE_POST_DAYS = 20
NAMES = {"pre": "before", "post": "after"}  # users do not know "pre" and "post"


def today_utc() -> date:
    return datetime.now(UTC).date()


def _days(window: Window) -> int:
    return (window.end - window.start).days + 1


def _bad(message: str, window: str | None = None) -> ApiError:
    return ApiError(422, "bad_window", message, {"window": window} if window else None)


def _check_fire(start: date, end: date | None, today: date) -> None:
    if start > today or (end is not None and end > today):
        raise _bad("The fire dates cannot be in the future.")
    if end is not None and end < start:
        raise _bad("The fire cannot end before it starts.")


def check_windows(fire_start: date, pre: Window, post: Window, today: date) -> None:
    """Raise bad_window unless both windows can be used for this fire."""
    _check_fire(fire_start, None, today)
    for name, window in (("pre", pre), ("post", post)):
        words = f"The window {NAMES[name]} the fire"
        if not MIN_DAYS <= _days(window) <= MAX_DAYS:
            raise _bad(f"{words} must be {MIN_DAYS} to {MAX_DAYS} days long.", name)
        if window.start < FIRST_DAY:
            raise _bad(f"{words} must start on {FIRST_DAY} or later.", name)
        if window.end > today:
            raise _bad(f"{words} cannot end in the future.", name)
    if pre.end >= fire_start:
        raise _bad("The window before the fire must end before the fire starts.", "pre")
    if post.start < fire_start:
        raise _bad("The window after the fire cannot start before the fire.", "post")


def seasons_differ(pre: Window, post: Window) -> bool:
    return season(pre.middle) != season(post.middle)


@dataclass(frozen=True)
class Suggestion:
    pre: Window
    post: Window
    season_mismatch: bool
    pre_previous_year: Window | None  # the alternative pre window when the seasons differ
    warnings: list[str]


def suggest(fire_start: date, fire_end: date | None, today: date) -> Suggestion:
    """Default windows. Without an end date the fire counts as still burning.

    Warnings: "post_too_short" while there are fewer than 5 days to look at, and "winter"
    when snow and frozen ground make the result unreliable.
    """
    _check_fire(fire_start, fire_end, today)
    pre = Window(fire_start - timedelta(days=PRE_DAYS), fire_start - timedelta(days=1))
    if pre.start < FIRST_DAY:
        raise _bad(f"There are no images before {FIRST_DAY}.", "pre")
    if fire_end is None:
        post = Window(max(fire_start, today - timedelta(days=ACTIVE_POST_DAYS)), today)
    else:
        post = Window(fire_end, min(fire_end + timedelta(days=POST_DAYS), today))
    return _judge(fire_start, pre, post)


def review(fire_start: date, pre: Window, post: Window, today: date) -> Suggestion:
    """The windows of the user, with the same season rule and warnings as our own."""
    check_windows(fire_start, pre, post, today)
    return _judge(fire_start, pre, post)


def _judge(fire_start: date, pre: Window, post: Window) -> Suggestion:
    mismatch = seasons_differ(pre, post)
    earlier = previous_year(post)
    while earlier.end >= fire_start:  # the fire began more than a year before the post window
        earlier = previous_year(earlier)
    warnings = []
    if _days(post) < MIN_DAYS:
        warnings.append("post_too_short")
    if "winter" in (season(pre.middle), season(post.middle)):
        warnings.append("winter")
    usable = mismatch and earlier.start >= FIRST_DAY
    return Suggestion(pre, post, mismatch, earlier if usable else None, warnings)


class DateWindow(BaseModel):
    """Both days are included."""

    model_config = ConfigDict(extra="forbid")

    start: date
    end: date

    def to_window(self) -> Window:
        return Window(self.start, self.end)

    @classmethod
    def of(cls, window: Window) -> "DateWindow":
        return cls(start=window.start, end=window.end)


class SuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fire_start: date
    fire_end: date | None = None
    geometry: AreaGeometry | None = None  # checked as well when given
    pre: DateWindow | None = None  # the user's own windows, to check instead of suggesting
    post: DateWindow | None = None

    @model_validator(mode="after")
    def _both_windows(self) -> "SuggestRequest":
        if (self.pre is None) != (self.post is None):
            raise ValueError("give both windows or none")
        return self


class SuggestedWindows(BaseModel):
    pre: DateWindow
    post: DateWindow
    season_mismatch: bool
    pre_previous_year: DateWindow | None
    warnings: list[str]
    area_km2: float | None
    tiles: int | None


router = APIRouter(tags=["windows"])


@router.post("/windows/suggest")
def suggest_windows(body: SuggestRequest, _: SignedIn) -> SuggestedWindows:
    """Default windows for a fire, or the user's own ones checked, with season warnings.

    Also checks the area if given.
    """
    area = check_area(body.geometry) if body.geometry else None
    if body.pre and body.post:
        found = review(body.fire_start, body.pre.to_window(), body.post.to_window(), today_utc())
    else:
        found = suggest(body.fire_start, body.fire_end, today_utc())
    return SuggestedWindows(
        pre=DateWindow.of(found.pre),
        post=DateWindow.of(found.post),
        season_mismatch=found.season_mismatch,
        pre_previous_year=(
            DateWindow.of(found.pre_previous_year) if found.pre_previous_year else None
        ),
        warnings=found.warnings,
        area_km2=round(area.area_km2, 2) if area else None,
        tiles=len(area.tiles) if area else None,
    )
