"""Areas that a user saved (spec §12)."""

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter
from geoalchemy2 import functions as geo
from geoalchemy2.shape import from_shape
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select

from terrascan.api.area import AreaGeometry, check_area
from terrascan.api.auth import SignedIn
from terrascan.api.db import Db
from terrascan.api.errors import ApiError
from terrascan.db.models import Area, User

MAX_AREAS = 100  # per user

router = APIRouter(tags=["areas"])


class NewArea(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    geometry: AreaGeometry


class AreaOut(BaseModel):
    id: uuid.UUID
    name: str
    geometry: dict[str, Any]


@router.post("/areas", status_code=201)
def save_area(body: NewArea, sessions: Db, user: SignedIn) -> AreaOut:
    checked = check_area(body.geometry)
    with sessions() as db, db.begin():
        # The lock on the user makes two requests at once count one after the other.
        db.execute(select(User.id).where(User.id == user.id).with_for_update())
        count = db.scalar(select(func.count()).select_from(Area).where(Area.user_id == user.id))
        if (count or 0) >= MAX_AREAS:
            raise ApiError(409, "too_many_areas", f"You can save at most {MAX_AREAS} areas.")
        area = Area(user_id=user.id, name=body.name, geom=from_shape(checked.geom, srid=4326))
        db.add(area)
        db.flush()
        shape = db.scalars(select(geo.ST_AsGeoJSON(Area.geom)).where(Area.id == area.id)).one()
        return AreaOut(id=area.id, name=area.name, geometry=json.loads(shape))


@router.get("/areas")
def list_areas(sessions: Db, user: SignedIn) -> list[AreaOut]:
    query = (
        select(Area.id, Area.name, geo.ST_AsGeoJSON(Area.geom).label("shape"))
        .where(Area.user_id == user.id)
        .order_by(Area.name, Area.id)
    )
    with sessions() as db:
        rows = db.execute(query).all()
    return [AreaOut(id=r.id, name=r.name, geometry=json.loads(r.shape)) for r in rows]
