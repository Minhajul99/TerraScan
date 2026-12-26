"""When a stored tile result may be used again (spec §10.4, ADR 0023)."""

from datetime import timedelta

from sqlalchemy import ColumnElement, and_, cast, or_
from sqlalchemy import Date as SqlDate

from terrascan.db.models import Job, TileResult

# New scenes can still appear in the archive for a few days after a window ends.
SETTLED = timedelta(days=5)


def same_inputs(job: type[Job] | Job = Job) -> ColumnElement[bool]:
    """The tile result was made from the same windows, sensors and versions as the job."""
    return and_(
        TileResult.pre_start == job.pre_start,
        TileResult.pre_end == job.pre_end,
        TileResult.post_start == job.post_start,
        TileResult.post_end == job.post_end,
        TileResult.sensors == job.sensors,
        # An unused sensor has no model, and NULL = NULL is not true in SQL.
        TileResult.sev_model_version.is_not_distinct_from(job.sev_model_version),
        TileResult.sar_model_version.is_not_distinct_from(job.sar_model_version),
        TileResult.pipeline_version == job.pipeline_version,
    )


def has_photos() -> ColumnElement[bool]:
    """An optical result has its photos. Those from before ADR 0027 do not, and are redone."""
    return or_(TileResult.severity_path.is_(None), TileResult.before_path.is_not(None))


def has_land() -> ColumnElement[bool]:
    """The result knows the kind of land. Those from before ADR 0031 do not, and are redone."""
    return TileResult.land_path.is_not(None)


def settled() -> ColumnElement[bool]:
    """The result was computed late enough to have seen every scene of its windows."""
    return TileResult.post_end <= cast(TileResult.computed_at, SqlDate) - SETTLED.days
