"""The maps that a user made, to find them again (spec §12)."""

import json
import uuid
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter
from geoalchemy2 import functions as geo
from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, case, func, select, true

from terrascan.api.auth import CurrentUser, SignedIn
from terrascan.api.db import Db
from terrascan.api.jobs import UNBURNED
from terrascan.api.wording import DISCLAIMER
from terrascan.db.models import Fire, Job, JobTile, SeverityStat

MAX_MAPS = 100
# A job does not store which fire it was for. It has the name of a fire of the same year when this
# much of the two areas together is in both. Less than half could be true for two fires.
SAME_AREA = 0.5
# The outlines are only for looking at, and for this comparison. Details are parts of their width.
DETAIL = 100

router = APIRouter(tags=["jobs"])


class FireName(BaseModel):
    name: str | None  # most fires have none
    source_id: str


class MapOut(BaseModel):
    """A severity job without its tiles and results."""

    id: uuid.UUID
    status: str
    fire: FireName | None  # None: the area is not that of a known fire
    outline: dict[str, Any]  # a rough one
    fire_start: date
    created_at: datetime
    burned_km2: float | None  # None: there is no result
    tiles_total: int
    tiles_done: int
    tiles_failed: int


class MapList(BaseModel):
    maps: list[MapOut]
    truncated: bool  # there are older ones
    disclaimer: str = DISCLAIMER


def _query(user: CurrentUser) -> Select[Any]:
    mine = (
        select(Job.id, Job.status, Job.geom, Job.fire_start, Job.created_at)
        .where(Job.user_id == user.id, Job.job_type == "severity")
        .order_by(Job.created_at.desc(), Job.id)
        .limit(MAX_MAPS + 1)
        .subquery("mine")
    )
    size = func.ST_Area(mine.c.geom)
    detail = func.sqrt(func.ST_Area(func.ST_Envelope(mine.c.geom))) / DETAIL

    near = (
        select(
            Fire.name,
            Fire.source_id,
            func.ST_SimplifyPreserveTopology(Fire.geom, detail).label("shape"),
        )
        .where(
            Fire.geom.op("&&")(mine.c.geom),
            Fire.year == func.extract("year", mine.c.fire_start),
            # Areas of other sizes cannot be the same. This leaves out most fires early.
            func.ST_Area(Fire.geom).between(size * SAME_AREA, size / SAME_AREA),
        )
        .correlate(mine)
        .lateral("near")
    )
    both = func.ST_Area(func.ST_Intersection(near.c.shape, mine.c.geom))
    share = both / (func.ST_Area(near.c.shape) + size - both)
    fire = (
        select(near.c.name, near.c.source_id)
        .where(share >= SAME_AREA)
        .order_by(share.desc())
        .limit(1)
        .correlate(mine)
        .lateral("fire")
    )

    def tiles(*where: ColumnElement[bool]) -> Any:
        count = select(func.count()).select_from(JobTile).where(JobTile.job_id == mine.c.id, *where)
        return count.scalar_subquery()

    burned = case((SeverityStat.severity_class == UNBURNED, 0), else_=SeverityStat.area_km2)
    rough = func.ST_Simplify(mine.c.geom, detail)
    # Null or empty when every part is smaller than the detail.
    outline = case(
        (func.coalesce(func.ST_IsEmpty(rough), True), func.ST_Envelope(mine.c.geom)), else_=rough
    )
    return (
        select(
            mine.c.id,
            mine.c.status,
            mine.c.fire_start,
            mine.c.created_at,
            fire.c.name,
            fire.c.source_id,
            geo.ST_AsGeoJSON(outline, 5).label("outline"),
            select(func.sum(burned))
            .where(SeverityStat.job_id == mine.c.id)
            .scalar_subquery()
            .label("burned_km2"),
            tiles().label("tiles_total"),
            tiles(JobTile.status == "done").label("tiles_done"),
            tiles(JobTile.status == "dead").label("tiles_failed"),
        )
        .select_from(mine)
        .outerjoin(fire, true())
        .order_by(mine.c.created_at.desc(), mine.c.id)
    )


@router.get("/jobs")
def list_maps(sessions: Db, user: SignedIn) -> MapList:
    """The user's own severity jobs, the newest first."""
    with sessions() as db:
        rows = db.execute(_query(user)).all()
    return MapList(
        maps=[
            MapOut(
                id=row.id,
                status=row.status,
                fire=FireName(name=row.name, source_id=row.source_id) if row.source_id else None,
                outline=json.loads(row.outline),
                fire_start=row.fire_start,
                created_at=row.created_at,
                burned_km2=row.burned_km2,
                tiles_total=row.tiles_total,
                tiles_done=row.tiles_done,
                tiles_failed=row.tiles_failed,
            )
            for row in rows[:MAX_MAPS]
        ],
        truncated=len(rows) > MAX_MAPS,
    )
