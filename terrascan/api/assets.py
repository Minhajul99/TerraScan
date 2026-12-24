"""Likely affected buildings and roads of a job (spec §8.2, §15.5).

Only the owner of the job gets them. There are no names or addresses in the database.
"""

import json
import uuid
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter
from geoalchemy2 import functions as geo
from pydantic import BaseModel
from sqlalchemy import case, func, select

from terrascan.api.auth import SignedIn
from terrascan.api.db import Db
from terrascan.api.jobs import ready_job
from terrascan.api.wording import CLASS_LABELS, DISCLAIMER, LIKELIHOOD
from terrascan.db.models import AffectedAsset, Result

MAX_FEATURES = 20_000
ORDER = (4, 3, 5, 2)  # the most serious class first (spec §8.2)

router = APIRouter(tags=["assets"])

AssetType = Literal["building", "road"]
Source = Literal["osm", "msft"]


class BuildingCount(BaseModel):
    severity_class: int
    label: str
    likelihood: str
    source: Source
    count: int


class RoadLength(BaseModel):
    severity_class: int
    label: str
    likelihood: str
    length_km: float


class AssetProperties(BaseModel):
    asset_type: AssetType
    severity_class: int
    label: str
    likelihood: str
    source: Source
    length_km: float | None


class AssetFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: dict[str, Any]
    properties: AssetProperties


class AssetCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[AssetFeature]


class AssetsOut(BaseModel):
    exposure: Literal["available", "not_available"]
    reason: Literal["outside_region", "no_assets", "failed"] | None  # why it is not available
    buildings: list[BuildingCount]
    roads: list[RoadLength]
    assets: AssetCollection
    truncated: bool  # the counts are complete, but there are more shapes than in assets
    osm_date: date | None  # how old the building and road data is
    msft_date: date | None
    s1_newest: date | None
    s2_newest: date | None
    sev_model_version: str | None
    sar_model_version: str | None
    pipeline_version: str
    disclaimer: str = DISCLAIMER


@router.get("/jobs/{job_id}/assets")
def get_assets(job_id: uuid.UUID, sessions: Db, user: SignedIn) -> AssetsOut:
    """Counts, lengths and shapes per class. "not_available" is not the same as none."""
    kind, severity = AffectedAsset.asset_type, AffectedAsset.severity_class
    order = case({c: n for n, c in enumerate(ORDER)}, value=severity)
    with sessions() as db:
        job = ready_job(db, job_id, user)
        result = db.scalars(select(Result).where(Result.job_id == job.id)).one()
        totals = db.execute(
            select(
                kind,
                severity,
                AffectedAsset.source,
                func.count().label("number"),
                func.sum(AffectedAsset.length_km).label("km"),
            )
            .where(AffectedAsset.job_id == job.id)
            .group_by(kind, severity, AffectedAsset.source)
            .order_by(kind, order, AffectedAsset.source)
        ).all()
        shapes = db.execute(
            select(
                kind,
                severity.label("severity"),
                AffectedAsset.source,
                AffectedAsset.length_km,
                geo.ST_AsGeoJSON(AffectedAsset.geom, 6).label("shape"),
            )
            .where(AffectedAsset.job_id == job.id)
            .order_by(kind, order, AffectedAsset.asset_id)
            .limit(MAX_FEATURES + 1)
        ).all()

    def words(value: int) -> dict[str, Any]:
        return {
            "severity_class": value,
            "label": CLASS_LABELS[value],
            "likelihood": LIKELIHOOD[value],
        }

    ready = result.exposure == "available"
    return AssetsOut(
        exposure="available" if ready else "not_available",
        # Jobs from before this step existed have no value here.
        reason=None if ready else (result.exposure or "failed"),  # type: ignore[arg-type]
        buildings=[
            BuildingCount(**words(t.severity_class), source=t.source, count=t.number)
            for t in totals
            if t.asset_type == "building"
        ],
        roads=[
            RoadLength(**words(t.severity_class), length_km=t.km)
            for t in totals
            if t.asset_type == "road"
        ],
        assets=AssetCollection(
            features=[
                AssetFeature(
                    geometry=json.loads(s.shape),
                    properties=AssetProperties(
                        **words(s.severity),
                        asset_type=s.asset_type,
                        source=s.source,
                        length_km=s.length_km,
                    ),
                )
                for s in shapes[:MAX_FEATURES]
            ]
        ),
        truncated=len(shapes) > MAX_FEATURES,
        osm_date=result.osm_date,
        msft_date=result.msft_date,
        s1_newest=job.s1_newest,
        s2_newest=job.s2_newest,
        sev_model_version=job.sev_model_version,
        sar_model_version=job.sar_model_version,
        pipeline_version=job.pipeline_version,
    )
