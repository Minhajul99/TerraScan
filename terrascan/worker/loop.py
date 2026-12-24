"""The worker: claim, process, store, merge (spec §10.3)."""

import logging
import multiprocessing
import os
import socket
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Event

from opentelemetry.trace import Status, StatusCode
from shapely import from_wkb, to_wkb
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from terrascan.grid.tiling import tiles_covering
from terrascan.logs import job_context, redact, setup_logging
from terrascan.pipeline.isolate import run_isolated
from terrascan.telemetry import continue_trace, meter, tracer
from terrascan.worker import queue
from terrascan.worker.merge import MergeOutput, MergeSpec, merge_rasters
from terrascan.worker.tile import TileOutput, TileSpec, process_tile

logger = logging.getLogger(__name__)

IDLE_S = 0.5
REAP_EVERY_S = 60.0
DATABASE_WAIT_S = 5.0
MERGE_TIMEOUT_S = 300.0

_tiles = meter.create_counter("terrascan.tiles", description="Tiles by outcome")
_tile_time = meter.create_histogram("terrascan.tile.duration", unit="s")
_composites = meter.create_counter("terrascan.composites", description="By cache hit or miss")
_job_age = meter.create_gauge("terrascan.newest_image.age", unit="d")
_queue = meter.create_gauge("terrascan.queue.length", description="Tasks waiting")


def _tile_in_child(spec: TileSpec, job_id: str) -> TileOutput:
    setup_logging()
    with job_context(job_id):
        return process_tile(spec)


def _merge_in_child(spec: MergeSpec) -> MergeOutput:
    setup_logging()
    with job_context(spec.job_id):
        return merge_rasters(spec)


def worker_name() -> str:
    """Different for every start, so a restarted worker cannot finish an old task."""
    return f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}"


def refuse_admin(engine: Engine) -> None:
    """No app connects as an admin (spec §15.7)."""
    query = text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    with engine.connect() as db:
        if db.scalars(query).one():
            raise RuntimeError("the worker is connected as a superuser, use its own login")


@dataclass
class Worker:
    engine: Engine
    storage: str
    slots: int = 4
    tile_timeout_s: float = 240.0
    lease_s: float = queue.LEASE_S
    reap_every_s: float = REAP_EVERY_S
    # A tile that hangs is killed. The queue tries it again, so one attempt is enough here.
    run_tile: Callable[[TileSpec, str], TileOutput] | None = None
    run_merge: Callable[[MergeSpec], MergeOutput] | None = None
    name: str = field(default_factory=worker_name)
    stop: Event = field(default_factory=Event)

    def _tile(self, spec: TileSpec, job_id: str) -> TileOutput:
        if self.run_tile is not None:
            return self.run_tile(spec, job_id)
        return run_isolated(_tile_in_child, spec, job_id, timeout_s=self.tile_timeout_s, attempts=1)

    def _merge(self, spec: MergeSpec) -> MergeOutput:
        if self.run_merge is not None:
            return self.run_merge(spec)
        return run_isolated(_merge_in_child, spec, timeout_s=MERGE_TIMEOUT_S, attempts=1)

    def process(self, task: queue.TileTask) -> None:
        """One tile. The database is used before and after, never during."""
        context = continue_trace(task.traceparent)
        with (
            job_context(task.job_id),
            tracer.start_as_current_span("tile", context=context) as span,
        ):
            span.set_attributes(
                {"job.id": str(task.job_id), "tile.id": task.tile_id, "attempt": task.attempt}
            )
            try:
                output = self._tile(task.spec(self.storage), str(task.job_id))
            except Exception as error:
                reason = redact(f"{type(error).__name__}: {error}")
                span.set_status(Status(StatusCode.ERROR, reason[:200]))
                with self.engine.begin() as db:
                    status = queue.fail_tile(db, task, self.name, reason)
                _tiles.add(1, {"outcome": status or "lost"})
                logger.warning(
                    "tile %s failed, now %s: %s", task.tile_id, status, reason[: queue.MAX_ERROR]
                )
                return
            with self.engine.begin() as db:
                stored = queue.finish_tile(db, task, self.name, output)
            _tiles.add(1, {"outcome": "done" if stored else "lost"})
            _tile_time.record(output.seconds)
            _composites.add(output.cached_composites, {"cache": "hit"})
            _composites.add(len(output.new_composites), {"cache": "miss"})
            logger.info(
                "tile %s %s in %.1f s, %d composites from cache",
                task.tile_id,
                "done" if stored else "finished too late",
                output.seconds,
                output.cached_composites,
            )

    def merge(self, task: queue.MergeTask) -> None:
        context = continue_trace(task.traceparent)
        with job_context(task.job_id), tracer.start_as_current_span("merge", context=context):
            if not task.tiles:
                with self.engine.begin() as db:
                    queue.fail_merge(db, task, "no tile succeeded", final=True)
                logger.error("job failed: no tile succeeded")
                return
            try:
                if task.missing:
                    raise RuntimeError(f"{task.missing} finished tiles have no result")
                area = tiles_covering(from_wkb(task.area_wkb)).geom_utm
                output = self._merge(
                    MergeSpec(
                        job_id=str(task.job_id),
                        epsg=task.epsg,
                        area_wkb=to_wkb(area),
                        tiles=task.tiles,
                        sensors=task.sensors,
                        storage=self.storage,
                    )
                )
            except Exception as error:
                reason = redact(f"{type(error).__name__}: {error}")
                with self.engine.begin() as db:
                    queue.fail_merge(db, task, reason)
                logger.warning("merge failed: %s", reason[: queue.MAX_ERROR])
                return
            with self.engine.begin() as db:
                stored = queue.finish_merge(db, task, output)
            for sensor, newest in (("s1", task.s1_newest), ("s2", task.s2_newest)):
                if newest is not None:
                    age = (datetime.now(UTC).date() - newest).days
                    _job_age.set(age, {"sensor": sensor})
            logger.info(
                "job %s: %d tiles, %d missing",
                "merged" if stored else "merged too late",
                len(task.tiles),
                task.dead,
            )

    def _fill(self, pool: ThreadPoolExecutor, free: int) -> list[Future[None]]:
        """Start merges first: they are short, and somebody waits for the map."""
        started = []
        while free > 0:
            with self.engine.begin() as db:
                merge = queue.claim_merge(db, self.lease_s)
            if merge is None:
                break
            started.append(pool.submit(self.merge, merge))
            free -= 1
        if free > 0:
            with self.engine.begin() as db:
                tasks = queue.claim_tiles(db, self.name, free, self.lease_s)
            started += [pool.submit(self.process, task) for task in tasks]
        return started

    def _reap(self) -> None:
        with self.engine.begin() as db:
            freed = queue.reap(db)
            _queue.set(queue.queue_length(db))
        if freed:
            logger.warning("took back %d tasks of workers that stopped", freed)

    def run(self) -> None:
        """Work until stop is set. Then give the open tasks back at once."""
        logger.info("worker %s started with %d slots", self.name, self.slots)
        running: set[Future[None]] = set()
        next_reap = 0.0
        with ThreadPoolExecutor(self.slots, thread_name_prefix="tile") as pool:
            while not self.stop.is_set():
                try:
                    if time.monotonic() >= next_reap:
                        self._reap()
                        next_reap = time.monotonic() + self.reap_every_s
                    running |= set(self._fill(pool, self.slots - len(running)))
                except SQLAlchemyError as error:
                    # For example a database restart. Leases cover what was running.
                    logger.error("database problem: %s", type(error).__name__)
                    self.stop.wait(DATABASE_WAIT_S)
                self.stop.wait(IDLE_S if len(running) in (0, self.slots) else 0.2)
                for future in [f for f in running if f.done()]:
                    running.remove(future)
                    if problem := future.exception():
                        logger.error("a task ended with %s", type(problem).__name__)
            self._shut_down()
        logger.info("worker %s stopped", self.name)

    def _shut_down(self) -> None:
        try:
            with self.engine.begin() as db:
                given_back = queue.release(db, self.name)
            logger.info("gave back %d tasks", given_back)
        except SQLAlchemyError as error:
            logger.error("could not give tasks back: %s", type(error).__name__)
        # The threads wait for these. What they still report is ignored: the tasks are free.
        for child in multiprocessing.active_children():
            child.kill()
