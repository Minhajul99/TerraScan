"""The worker: claim, process, store, merge (spec §10.3)."""

import logging
import multiprocessing
import os
import socket
import time
import uuid
from collections.abc import Callable, Collection, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Event

from opentelemetry.trace import Span, Status, StatusCode
from shapely import from_wkb, to_wkb
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from terrascan.db.engine import is_admin
from terrascan.exposure.join import find_affected, record
from terrascan.grid.region import in_nl
from terrascan.grid.tiling import tiles_covering
from terrascan.logs import job_context, redact, setup_logging
from terrascan.pipeline.isolate import preload, run_isolated, run_many
from terrascan.pipeline.storage import open_storage
from terrascan.recovery.map import RecoveryMapSpec, YearTiles, draw_maps
from terrascan.recovery.series import add_up, newest_image
from terrascan.telemetry import continue_trace, meter, tracer
from terrascan.wake import WakeError, WakeQueue
from terrascan.worker import queue
from terrascan.worker.group import Output, Spec, TileFailure, process_group
from terrascan.worker.merge import MergeOutput, MergeSpec, merge_rasters

logger = logging.getLogger(__name__)

PAUSE_S = 0.2  # between two looks at the queue. Somebody waits for the map
REAP_EVERY_S = 60.0
STOP_CHECK_S = 1.0  # how often to look for jobs that the user stopped
DATABASE_WAIT_S = 5.0
MERGE_TIMEOUT_S = 300.0
EXPOSURE_TIMEOUT_MS = 180_000  # per statement, and there are two

_tiles = meter.create_counter("terrascan.tiles", description="Tiles by outcome")
_tile_time = meter.create_histogram("terrascan.tile.duration", unit="s")
_composites = meter.create_counter("terrascan.composites", description="By cache hit or miss")
_job_age = meter.create_gauge("terrascan.newest_image.age", unit="d")
_queue = meter.create_gauge("terrascan.queue.length", description="Tasks waiting")


def _merge_in_child(spec: MergeSpec) -> MergeOutput:
    setup_logging()
    with job_context(spec.job_id):
        return merge_rasters(spec)


def _maps_in_child(spec: RecoveryMapSpec) -> dict[int, str]:
    setup_logging()
    with job_context(spec.job_id):
        return draw_maps(spec)


def worker_name() -> str:
    """Different for every start, so a restarted worker cannot finish an old task."""
    return f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}"


def refuse_admin(engine: Engine) -> None:
    """No app connects as an admin (spec §15.7)."""
    with engine.connect() as db:
        if is_admin(db):
            raise RuntimeError("the worker is connected as an admin, use its own login")


@dataclass
class Worker:
    engine: Engine
    storage: str
    slots: int = 4
    tile_timeout_s: float = 240.0
    lease_s: float = queue.LEASE_S  # of tiles, not of the merge
    reap_every_s: float = REAP_EVERY_S
    wake: WakeQueue | None = None  # only in Azure
    # Tests replace these. Otherwise the work happens in processes that can be killed.
    run_tile: Callable[[Spec, str], Output] | None = None
    run_merge: Callable[[MergeSpec], MergeOutput] | None = None
    run_maps: Callable[[RecoveryMapSpec], dict[int, str]] | None = None
    name: str = field(default_factory=worker_name)
    stop: Event = field(default_factory=Event)
    _cancelled: frozenset[uuid.UUID] = frozenset()  # running jobs that the user stopped

    def _results(
        self, specs: Sequence[Spec], job_id: uuid.UUID
    ) -> Iterator[tuple[int, Output | TileFailure]]:
        """Position and result of each tile. Ends early when the user stops the job.

        A group that hangs is killed. The queue tries its tiles again, one by one.
        """
        if self.run_tile is None:
            yield from run_many(
                process_group,
                specs,
                str(job_id),
                timeout_s=self.tile_timeout_s,
                stopped=lambda: job_id in self._cancelled,
            )
            return
        for place, spec in enumerate(specs):
            if job_id in self._cancelled:
                return
            try:
                yield place, self.run_tile(spec, str(job_id))
            except Exception as error:
                yield place, TileFailure(f"{type(error).__name__}: {error}")

    def _merge(self, spec: MergeSpec) -> MergeOutput:
        if self.run_merge is not None:
            return self.run_merge(spec)
        return run_isolated(_merge_in_child, spec, timeout_s=MERGE_TIMEOUT_S, attempts=1)

    def process(self, group: Sequence[queue.TileTask]) -> None:
        """Neighbouring tiles of one job. The database is used after each one, never during."""
        job_id = group[0].job_id
        with (
            job_context(job_id),
            tracer.start_as_current_span(
                "tiles", context=continue_trace(group[0].traceparent)
            ) as span,
        ):
            span.set_attributes({"job.id": str(job_id), "tiles": len(group)})
            open_tasks = dict(enumerate(group))
            try:
                specs = [task.spec(self.storage) for task in group]
                for place, result in self._results(specs, job_id):
                    task = open_tasks.pop(place)
                    if isinstance(result, TileFailure):
                        self._failed(task, result.reason, span)
                    else:
                        self._finished(task, result)
            except Exception as error:
                # The process hung or crashed. Nobody knows which tile it was.
                for task in open_tasks.values():
                    self._failed(task, f"{type(error).__name__}: {error}", span)

    def _finished(self, task: queue.TileTask, output: Output) -> None:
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

    def _failed(self, task: queue.TileTask, reason: str, span: Span) -> None:
        reason = redact(reason)
        with self.engine.begin() as db:
            status = queue.fail_tile(db, task, self.name, reason)
        if status is not None:
            span.set_status(Status(StatusCode.ERROR, reason[:200]))
        _tiles.add(1, {"outcome": status or "lost"})
        logger.warning(
            "tile %s failed, now %s: %s", task.tile_id, status, reason[: queue.MAX_ERROR]
        )

    def merge(self, task: queue.MergeTask) -> None:
        context = continue_trace(task.traceparent)
        with job_context(task.job_id), tracer.start_as_current_span("merge", context=context):
            if task.job_type == "recovery":
                self.finish_recovery(task)
                return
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
                stored = queue.store_merge(db, task, output)
            stored = stored and self._expose(task)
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

    def _expose(self, task: queue.MergeTask) -> bool:
        """Buildings and roads (spec §8.2), then the end of the job.

        The map is stored by now. So when this step fails for good, the job still succeeds,
        and the result says that the list of assets is missing.
        """
        area = from_wkb(task.area_wkb)
        try:
            with self.engine.begin() as db:
                # For this transaction only.
                timeout = text("SELECT set_config('statement_timeout', :ms, true)")
                db.execute(timeout, {"ms": str(EXPOSURE_TIMEOUT_MS)})
                if in_nl(area):
                    exposure = find_affected(db, task.job_id)
                else:
                    exposure = "outside_region"
                    record(db, task.job_id, exposure)
                done = queue.finish_job(db, task)
        except SQLAlchemyError as error:
            logger.warning("exposure failed: %s", type(error).__name__)
            with self.engine.begin() as db:
                if not queue.last_attempt(task):
                    queue.fail_merge(db, task, f"exposure: {type(error).__name__}")
                    return False
                record(db, task.job_id, "failed")
                return queue.finish_job(db, task)
        logger.info("exposure: %s", exposure)
        return done

    def finish_recovery(self, task: queue.MergeTask) -> None:
        """Add up the tiles of a recovery job, and draw a map for each year."""
        with self.engine.begin() as db:
            found = queue.tile_stats(db, task)
        if not found:
            with self.engine.begin() as db:
                queue.fail_merge(db, task, "no tile succeeded", final=True)
            logger.error("job failed: no tile succeeded")
            return
        sums = [(year, stats) for _, year, stats in found]
        series = add_up(sums)
        controls = {row.year: row.control_nbr_mean for row in series}
        years = tuple(
            YearTiles(
                year,
                control,
                tuple((tile, s["nbr"]) for tile, y, s in found if y == year and s.get("nbr")),
            )
            for year, control in controls.items()
            if control is not None
        )
        years = tuple(year for year in years if year.tiles)
        spec = RecoveryMapSpec(str(task.job_id), task.epsg, years, self.storage)
        try:
            if self.run_maps is not None:
                maps = self.run_maps(spec)
            elif not years:
                maps = {}
            else:
                maps = run_isolated(_maps_in_child, spec, timeout_s=MERGE_TIMEOUT_S, attempts=1)
        except Exception as error:
            reason = redact(f"{type(error).__name__}: {error}")
            with self.engine.begin() as db:
                queue.fail_merge(db, task, reason)
            logger.warning("recovery maps failed: %s", reason[: queue.MAX_ERROR])
            return
        with self.engine.begin() as db:
            stored = queue.finish_recovery(db, task, series, newest_image(sums), maps)
        logger.info(
            "recovery %s: %d tiles, %d maps",
            "stored" if stored else "too late",
            len(sums),
            len(maps),
        )

    def _fill(self, pool: ThreadPoolExecutor, free: int) -> dict[Future[None], uuid.UUID]:
        """Start merges first: they are short, and somebody waits for the map.

        Returns the job of each new piece of work.
        """
        started = {}
        while free > 0:
            with self.engine.begin() as db:
                merge = queue.claim_merge(db)
            if merge is None:
                break
            started[pool.submit(self.merge, merge)] = merge.job_id
            free -= 1
        while free > 0:
            with self.engine.begin() as db:
                group = queue.claim_group(db, self.name, self.lease_s)
            if not group:
                break
            started[pool.submit(self.process, group)] = group[0].job_id
            free -= 1
        return started

    def _look_for_stops(self, jobs: Sequence[uuid.UUID]) -> None:
        """The threads of a stopped job see this within a second, and kill their process."""
        if jobs:
            with self.engine.begin() as db:
                self._cancelled = frozenset(queue.cancelled(db, jobs))

    def _reap(self) -> None:
        with self.engine.begin() as db:
            queue.renew(db, self.name, self.lease_s)
        with self.engine.begin() as db:
            freed = queue.reap(db)
            _queue.set(queue.queue_length(db))
        if freed:
            logger.warning("took back %d tasks of workers that stopped", freed)

    def _rest(self, running: Collection[uuid.UUID] = ()) -> None:
        """Take the notes away when all jobs are over. Then Azure stops this worker.

        The notes are read before the jobs. A job is stored before its note, so each of these
        notes belongs to a job that the query sees. The same is true for deleted accounts.
        """
        notes = []
        try:
            notes = self.wake.notes() if self.wake else []
        except WakeError as error:
            logger.warning("the wake-up queue does not answer: %s", error)
        waiting = self._remove_files(running)
        if self.wake is None or not notes or waiting:
            return
        with self.engine.begin() as db:
            busy = queue.unfinished(db)
        if busy:
            return
        try:
            self.wake.drop(notes)
        except WakeError as error:
            logger.warning("the wake-up queue does not answer: %s", error)

    def _remove_files(self, running: Collection[uuid.UUID]) -> bool:
        """The files of deleted accounts (ADR 0043). True when some have to wait.

        A job that is still running here could write one more file, so it has to stop first.
        When the storage refuses, the worker may sleep: awake costs money. It tries again when
        something else wakes it.
        """
        with self.engine.begin() as db:
            jobs = queue.files_to_remove(db)
        for job in jobs:
            if job in running:
                continue
            with job_context(job):
                try:
                    open_storage(self.storage).remove_job(job)
                except Exception as error:
                    logger.error("could not remove the files: %s", type(error).__name__)
                    continue
                with self.engine.begin() as db:
                    queue.files_removed(db, job)
                logger.info("files of a deleted account removed")
        with self.engine.begin() as db:
            queue.forget_removed(db)
        return any(job in running for job in jobs)

    def run(self) -> None:
        """Work until stop is set. Then give the open tasks back at once."""
        logger.info("worker %s started with %d slots", self.name, self.slots)
        preload(__name__)  # for the merge, when a tile comes first (T-9.4)
        running: dict[Future[None], uuid.UUID] = {}
        next_reap = next_look = 0.0
        with ThreadPoolExecutor(self.slots, thread_name_prefix="tile") as pool:
            while not self.stop.is_set():
                try:
                    if time.monotonic() >= next_reap:
                        self._reap()
                        self._rest(set(running.values()))
                        next_reap = time.monotonic() + self.reap_every_s
                    if time.monotonic() >= next_look:
                        self._look_for_stops(list(set(running.values())))
                        next_look = time.monotonic() + STOP_CHECK_S
                    running |= self._fill(pool, self.slots - len(running))
                except SQLAlchemyError as error:
                    # For example a database restart. Leases cover what was running.
                    logger.error("database problem: %s", type(error).__name__)
                    self.stop.wait(DATABASE_WAIT_S)
                self.stop.wait(PAUSE_S)
                for future in [f for f in running if f.done()]:
                    del running[future]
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
