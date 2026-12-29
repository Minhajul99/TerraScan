"""What a user may add to their profile: picture, birthday, phone and where they live (ADR 0037).

All of it is optional, and only the user gets it. There is no id in the paths, so there is no
way to ask for somebody else. Names and email addresses are not here (ADR 0036).
"""

import base64
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import AfterValidator, Base64Bytes, BaseModel, ConfigDict, StringConstraints
from sqlalchemy.dialects.postgresql import insert

from terrascan.api.auth import CurrentUser, SignedIn
from terrascan.api.db import Db, Sessions
from terrascan.api.errors import ApiError
from terrascan.db.models import UserDetails

MAX_PICTURE_BYTES = 100_000  # the web app sends about 30 kB
OLDEST = date(1900, 1, 1)

router = APIRouter(tags=["profile"])


def _possible(birthday: date) -> date:
    if not OLDEST <= birthday <= datetime.now(UTC).date():
        raise ValueError("not a possible birthday")
    return birthday


def _enough_digits(phone: str) -> str:
    if sum(character.isdigit() for character in phone) < 5:
        raise ValueError("not a phone number")
    return phone


Phone = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=5, max_length=25, pattern=r"^\+?[0-9 ().-]+$"
    ),
    AfterValidator(_enough_digits),
]

# No control characters: the database refuses some of them.
Place = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=128, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]


class Details(BaseModel):
    model_config = ConfigDict(extra="forbid")

    birthday: Annotated[date, AfterValidator(_possible)] | None
    phone: Phone | None
    city: Place | None
    state: Place | None  # or province
    country: Place | None


class NewPicture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jpeg: Base64Bytes | None  # None removes it


class ProfileOut(BaseModel):
    birthday: date | None = None
    phone: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    picture: str | None = None  # a data URL


def _profile(sessions: Sessions, user: CurrentUser) -> ProfileOut:
    with sessions() as db:
        found = db.get(UserDetails, user.id)
    if found is None:
        return ProfileOut()
    picture = found.picture and "data:image/jpeg;base64," + base64.b64encode(found.picture).decode()
    return ProfileOut(
        birthday=found.birthday,
        phone=found.phone,
        city=found.city,
        state=found.state,
        country=found.country,
        picture=picture or None,
    )


def _save(sessions: Sessions, user: CurrentUser, values: dict[str, Any]) -> ProfileOut:
    query = insert(UserDetails).values(user_id=user.id, **values)
    with sessions() as db, db.begin():
        db.execute(query.on_conflict_do_update(index_elements=["user_id"], set_=values))
    return _profile(sessions, user)


@router.get("/profile")
def read_profile(sessions: Db, user: SignedIn) -> ProfileOut:
    return _profile(sessions, user)


@router.post("/profile")
def save_details(body: Details, sessions: Db, user: SignedIn) -> ProfileOut:
    return _save(sessions, user, body.model_dump())


@router.post("/profile/picture")
def save_picture(body: NewPicture, sessions: Db, user: SignedIn) -> ProfileOut:
    """The bytes are kept as they are. Nothing on our side opens the picture."""
    if body.jpeg is not None:
        if len(body.jpeg) > MAX_PICTURE_BYTES:
            raise ApiError(413, "picture_too_large", "The picture is too large.")
        if not (body.jpeg.startswith(b"\xff\xd8\xff") and body.jpeg.endswith(b"\xff\xd9")):
            raise ApiError(422, "not_a_picture", "The picture has to be a JPEG file.")
    return _save(sessions, user, {"picture": body.jpeg})
