"""The job queue in PostgreSQL (spec §10.3, ADR 0002, ADR 0023).

Every function is one short transaction of the caller. Nothing here runs while a tile is
being processed. A worker may only finish what it still holds: after its lease ended, the
task belongs to somebody else.
"""

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, get_args

from sqlalchemy import Connection, delete, text
from sqlalchemy.dialects.postgresql import insert

from terrascan.db.models import (
    Composite,
    LandStat,
    Recovery,
    RecoveryMap,
    Result,
    SeverityPolygon,
    SeverityStat,
    TileResult,
)
from terrascan.grid.tiling import TileId, group_of, tile_box_lonlat
from terrascan.pipeline.storage import Layer
from terrascan.pipeline.windows import Window, summer
from terrascan.recovery.series import YearClass
from terrascan.recovery.tile import RecoveryOutput, RecoverySpec
from terrascan.worker.merge import MergeOutput, TileFiles
from terrascan.worker.tile import (
    CachedComposite,
    ModelRef,
    TileOutput,
    TileSpec,
    in_windows,
    usable_cache,
)

LEASE_S = 180  # of a tile. Its worker renews it every minute (ADR 0045)
MERGE_LEASE_S = 600  # nobody renews this one, so it covers the longest merge
MAX_ATTEMPTS = 3
BACKOFF_S = (30, 120, 480)  # after the first, second and third failure
MAX_ERROR = 500  # characters


@dataclass(frozen=True)
class RecoveryPart:
    """What a recovery task has on top of a severity task."""

    year: int
    burn_map: str  # the best-available layer of the parent job
    fires: tuple[bytes, ...]  # known perimeters near the tile, longitude and latitude


@dataclass(frozen=True)
class TileTask:
    id: int
    job_id: uuid.UUID
    tile_id: str
    attempt: int
    traceparent: str | None
    pre: Window | None  # empty for recovery
    post: Window | None
    sensors: tuple[Any, ...]
    sev: ModelRef | None
    sar: ModelRef | None
    pipeline_version: str
    cached: tuple[CachedComposite, ...]
    recovery: RecoveryPart | None = None

    def spec(self, storage: str) -> TileSpec | RecoverySpec:
        if self.recovery is not None:
            return RecoverySpec(
                tile_id=self.tile_id,
                year=self.recovery.year,
                burn_map=self.recovery.burn_map,
                fires=self.recovery.fires,
                pipeline_version=self.pipeline_version,
                cached=self.cached,
                storage=storage,
                today=datetime.now(UTC).date(),
            )
        if self.pre is None or self.post is None:
            raise RuntimeError("the job has no windows")
        return TileSpec(
            tile_id=self.tile_id,
            pre=self.pre,
            post=self.post,
            sensors=self.sensors,
            sev=self.sev,
            sar=self.sar,
            pipeline_version=self.pipeline_version,
            cached=self.cached,
            storage=storage,
            today=datetime.now(UTC).date(),
        )


_CLAIM = text("""
    UPDATE job_tiles SET status = 'claimed', claimed_by = :worker, attempts = attempts + 1,
        lease_until = now() + make_interval(secs => :lease)
    WHERE id IN (
        SELECT id FROM job_tiles
        WHERE status IN ('pending', 'retry') AND next_attempt_at <= now()
        ORDER BY id LIMIT :count FOR UPDATE SKIP LOCKED)
    RETURNING id
""")
_FIRST = text("""
    SELECT id, job_id, year, tile_id, attempts FROM job_tiles
    WHERE status IN ('pending', 'retry') AND next_attempt_at <= now()
    ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED
""")
_NEAR = text("""
    SELECT id FROM job_tiles
    WHERE job_id = :job AND year IS NOT DISTINCT FROM CAST(:year AS integer)
        AND tile_id = ANY(:tiles) AND attempts = 0
        AND status IN ('pending', 'retry') AND next_attempt_at <= now()
    ORDER BY id FOR UPDATE SKIP LOCKED
""")
_TAKE = text("""
    UPDATE job_tiles SET status = 'claimed', claimed_by = :worker, attempts = attempts + 1,
        lease_until = now() + make_interval(secs => :lease)
    WHERE id = ANY(:ids)
""")
# Skips a job that another worker is starting right now, so claims never wait for each other.
_START_JOBS = text("""
    UPDATE jobs SET status = 'running'
    WHERE id IN (
        SELECT id FROM jobs
        WHERE status = 'queued' AND id IN (SELECT job_id FROM job_tiles WHERE id = ANY(:ids))
        FOR UPDATE SKIP LOCKED)
""")
_TASKS = text("""
    SELECT t.id, t.job_id, t.tile_id, t.attempts, j.traceparent, j.pre_start, j.pre_end,
        j.post_start, j.post_end, j.sensors, j.pipeline_version,
        j.sev_model_version, sev.sha256 AS sev_sha256,
        j.sar_model_version, sar.sha256 AS sar_sha256, t.year, parent.best_path AS burn_map
    FROM job_tiles t JOIN jobs j ON j.id = t.job_id
    LEFT JOIN results parent ON parent.job_id = j.parent_job_id
    LEFT JOIN model_versions sev ON sev.id = j.sev_model_version
    LEFT JOIN model_versions sar ON sar.id = j.sar_model_version
    WHERE t.id = ANY(:ids) ORDER BY t.id
""")
_COMPOSITES = text("""
    SELECT sensor, window_start, window_end, orbit, path, obs_count_mean, mixed_geometry, newest
    FROM composites WHERE tile_id = :tile AND pipeline_version = :version
""")


# Fires up to the year of the images. Older or newer ones do not matter for that year.
_FIRES = text("""
    SELECT ST_AsBinary(geom) FROM fires
    WHERE ST_Intersects(geom, ST_MakeEnvelope(:west, :south, :east, :north, 4326))
        AND ST_Dimension(geom) = 2 AND year <= :year
""")


def _model(version: str | None, sha256: str | None) -> ModelRef | None:
    return ModelRef(version, sha256) if version and sha256 else None


def _composites(db: Connection, tile: str, version: str) -> list[CachedComposite]:
    rows = db.execute(_COMPOSITES, {"tile": tile, "version": version})
    return [
        CachedComposite(
            sensor=r.sensor,
            window=Window(r.window_start, r.window_end),
            orbit=r.orbit,
            path=r.path,
            obs_count_mean=r.obs_count_mean,
            mixed_geometry=r.mixed_geometry,
            newest=r.newest,
        )
        for r in rows
    ]


def _recovery(db: Connection, tile: str, year: int, burn_map: str | None) -> RecoveryPart:
    if burn_map is None:
        raise RuntimeError("the severity job of a recovery job has no map")
    west, south, east, north = tile_box_lonlat(TileId.parse(tile))
    box = {"west": west, "south": south, "east": east, "north": north, "year": year}
    return RecoveryPart(year, burn_map, tuple(bytes(g) for g in db.scalars(_FIRES, box)))


def claim_tiles(
    db: Connection, worker: str, count: int, lease_s: float = LEASE_S
) -> list[TileTask]:
    """Take up to count tasks, oldest first. Workers never get the same one."""
    ids = list(db.scalars(_CLAIM, {"worker": worker, "count": count, "lease": lease_s}))
    return _tasks(db, ids)


def claim_group(db: Connection, worker: str, lease_s: float = LEASE_S) -> list[TileTask]:
    """Take the oldest task, and with it the open tasks of its neighbours (ADR 0032).

    They use the same images, so they download them together. A task that failed before goes
    alone: if it brings its process down again, it does not take the others with it.
    """
    first = db.execute(_FIRST).one_or_none()
    if first is None:
        return []
    ids = [first.id]
    if first.attempts == 0:
        near = [str(tile) for tile in group_of(TileId.parse(first.tile_id))]
        found = db.scalars(_NEAR, {"job": first.job_id, "year": first.year, "tiles": near})
        ids = sorted({first.id, *found})
    db.execute(_TAKE, {"worker": worker, "ids": ids, "lease": lease_s})
    return _tasks(db, ids)


def _tasks(db: Connection, ids: list[int]) -> list[TileTask]:
    """What the worker has to know about the tasks it has just claimed."""
    if not ids:
        return []
    db.execute(_START_JOBS, {"ids": ids})
    tasks = []
    for r in db.execute(_TASKS, {"ids": ids}).all():
        entries = _composites(db, r.tile_id, r.pipeline_version)
        pre = post = None
        if r.year is None:
            pre, post = Window(r.pre_start, r.pre_end), Window(r.post_start, r.post_end)
            cached = usable_cache(entries, pre, post)
        else:
            cached = in_windows(entries, summer(r.year))
        tasks.append(
            TileTask(
                id=r.id,
                job_id=r.job_id,
                tile_id=r.tile_id,
                attempt=r.attempts,
                traceparent=r.traceparent,
                pre=pre,
                post=post,
                sensors=tuple(r.sensors),
                sev=_model(r.sev_model_version, r.sev_sha256),
                sar=_model(r.sar_model_version, r.sar_sha256),
                pipeline_version=r.pipeline_version,
                cached=cached,
                recovery=_recovery(db, r.tile_id, r.year, r.burn_map) if r.year else None,
            )
        )
    return tasks


_HELD = "id = :id AND status = 'claimed' AND claimed_by = :worker AND attempts = :attempt"
_DONE = text(
    "UPDATE job_tiles SET status = 'done', lease_until = NULL, last_error = NULL WHERE " + _HELD  # noqa: S608 - constant
)
_FAILED = text(
    "UPDATE job_tiles SET status = :status, lease_until = NULL, last_error = :error, "  # noqa: S608 - constant
    "next_attempt_at = now() + make_interval(secs => :wait) WHERE " + _HELD
)


_STATS = text("UPDATE job_tiles SET stats = CAST(:stats AS jsonb) WHERE id = :id")


def finish_tile(
    db: Connection, task: TileTask, worker: str, output: TileOutput | RecoveryOutput
) -> bool:
    """Store the result and mark the task done, together. False if the lease was lost."""
    held = {"id": task.id, "worker": worker, "attempt": task.attempt}
    if db.execute(_DONE, held).rowcount != 1:
        return False
    for entry in output.new_composites:
        key = {
            "tile_id": task.tile_id,
            "sensor": entry.sensor,
            "window_start": entry.window.start,
            "window_end": entry.window.end,
            "orbit": entry.orbit,
            "pipeline_version": task.pipeline_version,
        }
        values = {
            "path": entry.path,
            "obs_count_mean": entry.obs_count_mean,
            "mixed_geometry": entry.mixed_geometry,
            "newest": entry.newest,
        }
        db.execute(
            insert(Composite)
            .values(**key, **values)
            .on_conflict_do_update(constraint="uq_composites_key", set_=values)
        )
    if isinstance(output, RecoveryOutput):
        db.execute(_STATS, {"id": task.id, "stats": json.dumps(output.stats())})
        return True
    if task.pre is None or task.post is None:
        raise RuntimeError("the job has no windows")
    key = {
        "tile_id": task.tile_id,
        "pre_start": task.pre.start,
        "pre_end": task.pre.end,
        "post_start": task.post.start,
        "post_end": task.post.end,
        "sensors": list(task.sensors),
        "sev_model_version": task.sev.version if task.sev else None,
        "sar_model_version": task.sar.version if task.sar else None,
        "pipeline_version": task.pipeline_version,
    }
    found: dict[str, Any] = {
        "severity_path": output.severity_path,
        "radar_path": output.radar_path,
        "best_path": output.best_path,
        "source_path": output.source_path,
        "before_path": output.before_path,
        "after_path": output.after_path,
        "land_path": output.land_path,
        "pre_fallback": output.pre_fallback,
        "mixed_geometry": output.mixed_geometry,
        "s1_newest": output.s1_newest,
        "s2_newest": output.s2_newest,
        "computed_at": text("now()"),
    }
    db.execute(
        insert(TileResult)
        .values(**key, **found)
        .on_conflict_do_update(constraint="uq_tile_results_key", set_=found)
    )
    return True


def fail_tile(db: Connection, task: TileTask, worker: str, error: str) -> str | None:
    """Try again later, or give up after MAX_ATTEMPTS. Returns the new status."""
    status = "dead" if task.attempt >= MAX_ATTEMPTS else "retry"
    changed = db.execute(
        _FAILED,
        {
            "id": task.id,
            "worker": worker,
            "attempt": task.attempt,
            "status": status,
            "error": error[:MAX_ERROR],
            "wait": BACKOFF_S[min(task.attempt, len(BACKOFF_S)) - 1],
        },
    ).rowcount
    return status if changed == 1 else None


_REAP_TILES = text("""
    UPDATE job_tiles SET lease_until = NULL, next_attempt_at = now(),
        status = CASE WHEN attempts >= :max THEN 'dead' ELSE 'retry' END,
        last_error = 'the worker stopped before it was finished'
    WHERE status = 'claimed' AND lease_until < now()
""")
_REAP_MERGES = text("""
    UPDATE jobs SET status = 'failed', finished_at = now(), merge_lease_until = NULL,
        error = coalesce(error, 'the merge did not finish')
    WHERE status IN ('merging', 'exposure') AND merge_attempts >= :max
        AND merge_lease_until < now()
""")


def reap(db: Connection) -> int:
    """Free tasks of workers that stopped. Returns how many tasks and merges it changed."""
    tiles = db.execute(_REAP_TILES, {"max": MAX_ATTEMPTS}).rowcount
    return tiles + db.execute(_REAP_MERGES, {"max": MAX_ATTEMPTS}).rowcount


def release(db: Connection, worker: str) -> int:
    """Give back every task of this worker, when it is told to stop. Not a failed attempt."""
    query = text(
        "UPDATE job_tiles SET status = 'retry', lease_until = NULL, attempts = attempts - 1 "
        "WHERE status = 'claimed' AND claimed_by = :worker"
    )
    return db.execute(query, {"worker": worker}).rowcount


def renew(db: Connection, worker: str, lease_s: float = LEASE_S) -> int:
    """Keep the tasks that this worker still processes. A worker that died cannot do this."""
    query = text(
        "UPDATE job_tiles SET lease_until = now() + make_interval(secs => :lease) "
        "WHERE status = 'claimed' AND claimed_by = :worker"
    )
    return db.execute(query, {"worker": worker, "lease": lease_s}).rowcount


def cancelled(db: Connection, jobs: Sequence[uuid.UUID]) -> set[uuid.UUID]:
    """Which of these jobs the user has stopped, or deleted with their account."""
    query = text(
        "SELECT asked.id FROM unnest(CAST(:jobs AS uuid[])) AS asked (id) WHERE NOT EXISTS "
        "(SELECT 1 FROM jobs WHERE jobs.id = asked.id AND jobs.status <> 'cancelled')"
    )
    return set(db.scalars(query, {"jobs": list(jobs)}))


def unfinished(db: Connection) -> bool:
    """Is there a job that still needs a worker, now or after a wait?"""
    query = text(
        "SELECT EXISTS (SELECT 1 FROM jobs "
        "WHERE status IN ('queued', 'running', 'merging', 'exposure'))"
    )
    return bool(db.scalars(query).one())


def files_to_remove(db: Connection) -> list[uuid.UUID]:
    """Jobs of deleted accounts that can still have files (ADR 0043)."""
    return list(db.scalars(text("SELECT job_id FROM removed_jobs WHERE NOT files_removed")))


def files_removed(db: Connection, job: uuid.UUID) -> None:
    query = text("UPDATE removed_jobs SET files_removed = true WHERE job_id = :job")
    db.execute(query, {"job": job})


def forget_removed(db: Connection) -> None:
    """The API counts these jobs for a day."""
    db.execute(
        text(
            "DELETE FROM removed_jobs WHERE files_removed AND created_at < now() - interval '1 day'"
        )
    )


def queue_length(db: Connection) -> int:
    query = text("SELECT count(*) FROM job_tiles WHERE status IN ('pending', 'retry')")
    return int(db.scalars(query).one())


@dataclass(frozen=True)
class MergeTask:
    job_id: uuid.UUID
    job_type: str
    attempt: int
    traceparent: str | None
    epsg: int
    area_wkb: bytes  # longitude and latitude
    sensors: tuple[str, ...]
    tiles: tuple[TileFiles, ...]
    dead: int
    missing: int  # done tasks without a result, which should never happen
    s1_newest: date | None
    s2_newest: date | None


# The lease covers a worker that dies during the merge. No row lock is held meanwhile.
_CLAIM_MERGE = text("""
    UPDATE jobs SET status = 'merging', merge_attempts = merge_attempts + 1,
        merge_lease_until = now() + make_interval(secs => :lease)
    WHERE id = (
        SELECT j.id FROM jobs j
        WHERE j.status IN ('queued', 'running', 'merging', 'exposure')
            AND j.merge_attempts < :max
            AND (j.merge_lease_until IS NULL OR j.merge_lease_until < now())
            AND NOT EXISTS (
                SELECT FROM job_tiles t WHERE t.job_id = j.id AND t.status NOT IN ('done', 'dead'))
        ORDER BY j.created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING id, job_type, merge_attempts, traceparent, epsg, sensors, ST_AsBinary(geom) AS area
""")
_MERGE_TILES = text("""
    SELECT t.tile_id, t.status, r.id AS result, r.severity_path, r.radar_path, r.best_path,
        r.source_path, r.before_path, r.after_path, r.land_path, r.s1_newest, r.s2_newest
    FROM job_tiles t JOIN jobs j ON j.id = t.job_id
    LEFT JOIN tile_results r ON r.tile_id = t.tile_id
        AND r.pre_start = j.pre_start AND r.pre_end = j.pre_end
        AND r.post_start = j.post_start AND r.post_end = j.post_end
        AND r.sensors = j.sensors AND r.pipeline_version = j.pipeline_version
        AND r.sev_model_version IS NOT DISTINCT FROM j.sev_model_version
        AND r.sar_model_version IS NOT DISTINCT FROM j.sar_model_version
    WHERE t.job_id = :job ORDER BY t.id
""")


def _newest(days: Sequence[date | None]) -> date | None:
    return max((d for d in days if d), default=None)


def claim_merge(db: Connection, lease_s: float = MERGE_LEASE_S) -> MergeTask | None:
    """The oldest job whose tasks are all done or dead.

    This also finds jobs that came entirely from the cache, and merges of a worker that
    died. Workers ask after every tile, so two that finish together cannot both miss it.
    """
    job = db.execute(_CLAIM_MERGE, {"lease": lease_s, "max": MAX_ATTEMPTS}).one_or_none()
    if job is None:
        return None
    rows = db.execute(_MERGE_TILES, {"job": job.id}).all()
    done = [r for r in rows if r.status == "done"]
    found = [r for r in done if r.result is not None]
    return MergeTask(
        job_id=job.id,
        job_type=job.job_type,
        attempt=job.merge_attempts,
        traceparent=job.traceparent,
        epsg=job.epsg,
        area_wkb=bytes(job.area),
        sensors=tuple(job.sensors),
        tiles=tuple(
            TileFiles(
                r.tile_id,
                r.severity_path,
                r.radar_path,
                r.best_path,
                r.source_path,
                r.before_path,
                r.after_path,
                r.land_path,
            )
            for r in found
        ),
        dead=len(rows) - len(done),
        missing=len(done) - len(found) if job.job_type == "severity" else 0,
        s1_newest=_newest([r.s1_newest for r in found]),
        s2_newest=_newest([r.s2_newest for r in found]),
    )


_MERGE_HELD = "id = :job AND status IN ('merging', 'exposure') AND merge_attempts = :attempt"
_EXPOSURE = text(
    "UPDATE jobs SET status = 'exposure', "  # noqa: S608 - constant
    "merge_lease_until = now() + make_interval(secs => :lease) WHERE " + _MERGE_HELD
)
_FINISH_JOB = text(
    "UPDATE jobs SET status = :status, finished_at = now(), merge_lease_until = NULL, "  # noqa: S608 - constant
    "error = NULL, s1_newest = :s1, s2_newest = :s2 WHERE " + _MERGE_HELD
)
_POLYGONS = text("""
    INSERT INTO severity_polygons (job_id, class, geom)
    SELECT :job, class, ST_GeomFromWKB(shape, 4326)
    FROM unnest(CAST(:classes AS smallint[]), CAST(:shapes AS bytea[])) AS p(class, shape)
""")
_FAIL_JOB = text(
    "UPDATE jobs SET error = :error, "  # noqa: S608 - constant
    "status = CASE WHEN :final THEN 'failed' ELSE status END, "
    "finished_at = CASE WHEN :final THEN now() END, "
    "merge_lease_until = CASE WHEN :final THEN NULL ELSE now() + make_interval(secs => :wait) END "
    "WHERE " + _MERGE_HELD
)


def finish_job(db: Connection, task: MergeTask, s2_newest: date | None = None) -> bool:
    """End the job. False if the lease was lost."""
    values = {
        "job": task.job_id,
        "attempt": task.attempt,
        "status": "partial" if task.dead else "succeeded",
        "s1": task.s1_newest,
        "s2": s2_newest or task.s2_newest,
    }
    return bool(db.execute(_FINISH_JOB, values).rowcount == 1)


def store_merge(
    db: Connection, task: MergeTask, output: MergeOutput, lease_s: float = MERGE_LEASE_S
) -> bool:
    """Store the map, areas and polygons, and go on to the exposure step.

    False if the lease was lost.
    """
    held = {"job": task.job_id, "attempt": task.attempt, "lease": lease_s}
    if db.execute(_EXPOSURE, held).rowcount != 1:
        return False
    paths = {f"{layer}_path": output.paths.get(layer) for layer in get_args(Layer)}
    db.execute(
        insert(Result)
        .values(job_id=task.job_id, **paths)
        .on_conflict_do_update(index_elements=["job_id"], set_=paths)
    )
    db.execute(delete(SeverityStat).where(SeverityStat.job_id == task.job_id))
    db.execute(
        insert(SeverityStat.__table__),  # type: ignore[arg-type]
        [
            {"job_id": task.job_id, "class": c, "area_km2": area, "uncertain_km2": unsure}
            for c, (area, unsure) in output.stats.items()
        ],
    )
    db.execute(delete(LandStat).where(LandStat.job_id == task.job_id))
    if output.land:
        db.execute(
            insert(LandStat.__table__),  # type: ignore[arg-type]
            [
                {
                    "job_id": task.job_id,
                    "land": land,
                    "class": c,
                    "area_km2": area,
                    "uncertain_km2": unsure,
                }
                for (land, c), (area, unsure) in output.land.items()
            ],
        )
    db.execute(delete(SeverityPolygon).where(SeverityPolygon.job_id == task.job_id))
    if output.polygons:
        classes, shapes = zip(*output.polygons, strict=True)
        db.execute(
            _POLYGONS, {"job": task.job_id, "classes": list(classes), "shapes": list(shapes)}
        )
    return True


def tile_stats(db: Connection, task: MergeTask) -> list[tuple[str, int, dict[str, Any]]]:
    """(tile, year, sums) of every finished recovery tile."""
    query = text(
        "SELECT tile_id, year, stats FROM job_tiles WHERE job_id = :job AND status = 'done' "
        "ORDER BY id"
    )
    return [(r.tile_id, r.year, r.stats) for r in db.execute(query, {"job": task.job_id})]


def finish_recovery(
    db: Connection,
    task: MergeTask,
    series: Sequence[YearClass],
    newest: date | None,
    maps: dict[int, str],
) -> bool:
    """Store the series and the maps and end the job, together. False if the lease was lost."""
    if not finish_job(db, task, newest):
        return False
    db.execute(delete(RecoveryMap).where(RecoveryMap.job_id == task.job_id))
    if maps:
        db.execute(
            insert(RecoveryMap.__table__),  # type: ignore[arg-type]
            [{"job_id": task.job_id, "year": year, "path": path} for year, path in maps.items()],
        )
    db.execute(delete(Recovery).where(Recovery.job_id == task.job_id))
    if series:
        db.execute(
            insert(Recovery.__table__),  # type: ignore[arg-type]
            [
                {
                    "job_id": task.job_id,
                    "year": row.year,
                    "class": row.severity_class,
                    "ndvi_mean": row.ndvi_mean,
                    "nbr_mean": row.nbr_mean,
                    "control_nbr_mean": row.control_nbr_mean,
                    "valid_fraction": row.valid_fraction,
                }
                for row in series
            ],
        )
    return True


def last_attempt(task: MergeTask) -> bool:
    return task.attempt >= MAX_ATTEMPTS


def fail_merge(db: Connection, task: MergeTask, error: str, final: bool = False) -> None:
    """Try again after a wait, or fail the job after MAX_ATTEMPTS."""
    final = final or last_attempt(task)
    db.execute(
        _FAIL_JOB,
        {
            "job": task.job_id,
            "attempt": task.attempt,
            "error": error[:MAX_ERROR],
            "final": final,
            "wait": BACKOFF_S[min(task.attempt, len(BACKOFF_S)) - 1],
        },
    )
