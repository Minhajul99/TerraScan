"""The queue and the worker with a real database (spec §10.3, T-5.7)."""

import multiprocessing
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from threading import Thread
from typing import Any

import numpy as np
import pytest
import shapely
from pyproj import Transformer
from shapely.geometry import box
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from terrascan.db.engine import create_db_engine
from terrascan.pipeline.storage import FolderStorage, job_path
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import Window
from terrascan.recovery.map import RecoveryMapSpec
from terrascan.recovery.tile import RecoveryOutput, RecoverySpec, Sums
from terrascan.wake import WakeError
from terrascan.worker import loop, queue
from terrascan.worker.loop import Worker, refuse_admin
from terrascan.worker.merge import MergeOutput, MergeSpec
from terrascan.worker.tile import CachedComposite, TileOutput, TileSpec

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]

PRE, POST = (
    Window(date(2025, 6, 19), date(2025, 8, 2)),
    Window(date(2025, 8, 20), date(2025, 9, 19)),
)
TILES = [f"32622-013{n}-2071" for n in range(4)]


def add_job(admin: Engine, tiles: list[str] = TILES, status: str = "pending") -> uuid.UUID:
    with admin.begin() as db:
        user = db.scalars(
            text("INSERT INTO users (entra_oid) VALUES (gen_random_uuid()) RETURNING id")
        ).one()
        job: uuid.UUID = db.scalars(
            text(
                "INSERT INTO jobs (user_id, job_type, geom, epsg, fire_start, pre_start, pre_end, "
                "post_start, post_end, sensors, sev_model_version, sar_model_version, "
                "pipeline_version) VALUES (:user, 'severity', "
                "ST_Multi(ST_MakeEnvelope(-53.2, 47.7, -53.1, 47.8, 4326)), 32622, '2025-08-03', "
                ":a, :b, :c, :d, ARRAY['s1', 's2'], 'sev-1', 'sar-1', :version) RETURNING id"
            ),
            {
                "user": user,
                "a": PRE.start,
                "b": PRE.end,
                "c": POST.start,
                "d": POST.end,
                "version": PIPELINE_VERSION,
            },
        ).one()
        for tile in tiles:
            db.execute(
                text("INSERT INTO job_tiles (job_id, tile_id, status) VALUES (:job, :tile, :s)"),
                {"job": job, "tile": tile, "s": status},
            )
    return job


def output(newest: date = POST.end, composites: tuple[CachedComposite, ...] = ()) -> TileOutput:
    return TileOutput(
        severity_path="s.tif",
        radar_path="r.tif",
        best_path="b.tif",
        source_path="o.tif",
        before_path="p.tif",
        after_path="q.tif",
        land_path="l.tif",
        pre_fallback=False,
        mixed_geometry=False,
        s1_newest=newest,
        s2_newest=date(2025, 9, 1),
        new_composites=composites,
        cached_composites=0,
        seconds=0.1,
    )


def merged(_: MergeSpec) -> MergeOutput:
    layers = ("severity", "radar", "best", "source", "before", "after", "forest")
    return MergeOutput(
        {name: f"jobs/x/{name}.tif" for name in layers},  # type: ignore[misc]
        {c: (c * 1.0, 0.5) for c in (1, 2, 3, 4, 5)},
        land={(10, 4): (3.0, 0.25), (50, 4): (1.0, 0.0)},
    )


def rows(engine: Engine, query: str, **values: Any) -> list[tuple[Any, ...]]:
    with engine.connect() as db:
        return [tuple(r) for r in db.execute(text(query), values)]


def test_workers_get_different_tasks_oldest_job_first(live: Any) -> None:
    first, second = add_job(live.admin), add_job(live.admin)
    with live.worker.begin() as a, live.worker.begin() as b:
        got_a = queue.claim_tiles(a, "a", 3)
        got_b = queue.claim_tiles(b, "b", 3)  # a has not committed yet
    assert [t.job_id for t in got_a] == [first] * 3
    assert [t.job_id for t in got_b] == [first, second, second]
    assert not {t.id for t in got_a} & {t.id for t in got_b}
    assert dict(rows(live.admin, "SELECT id, status FROM jobs")) == dict.fromkeys(
        (first, second), "running"
    )
    task = got_a[0]
    assert (task.pre, task.post, task.sensors) == (PRE, POST, ("s1", "s2"))
    assert task.sev is not None
    assert (task.sev.version, task.sev.sha256) == ("sev-1", "a" * 64)


def test_neighbours_are_taken_together(live: Any) -> None:
    """ADR 0032: they share their downloads. Another job, year or group does not belong to it."""
    near = ["32622-0132-2071", "32622-0133-2071", "32622-0132-2070"]
    first = add_job(live.admin, ["32622-0136-2071", *near])
    add_job(live.admin, near)
    with live.worker.begin() as a, live.worker.begin() as b:
        one, two = queue.claim_group(a, "a"), queue.claim_group(b, "b")
        three, four = queue.claim_group(a, "a"), queue.claim_group(b, "b")
    assert [t.tile_id for t in one] == ["32622-0136-2071"]
    assert [(t.job_id, t.tile_id) for t in two] == [(first, tile) for tile in near]
    assert len(three) == 3
    assert four == []


def test_a_task_that_failed_goes_alone(live: Any) -> None:
    """It may have brought down the process of its group."""
    add_job(live.admin, TILES[:2])
    with live.worker.begin() as db:
        group = queue.claim_group(db, "a")
        assert len(group) == 2
        for task in group:
            queue.fail_tile(db, task, "a", "the process crashed")
    with live.admin.begin() as db:
        db.execute(text("UPDATE job_tiles SET next_attempt_at = now()"))
    with live.worker.begin() as db:
        assert [len(queue.claim_group(db, "a")) for _ in range(3)] == [1, 1, 0]


def test_a_working_worker_keeps_its_tasks(live: Any) -> None:
    add_job(live.admin, TILES[:2])
    with live.worker.begin() as db:
        queue.claim_group(db, "a", lease_s=-1)
        assert queue.renew(db, "b") == 0
        assert queue.renew(db, "a") == 2
        assert queue.reap(db) == 0


def test_retry_with_growing_waits_then_dead(live: Any) -> None:
    add_job(live.admin, TILES[:1])
    waits = []
    for attempt in (1, 2, 3):
        with live.worker.begin() as db:
            (task,) = queue.claim_tiles(db, "a", 1)
            assert task.attempt == attempt
            status = queue.fail_tile(db, task, "a", "x" * 9000)
        assert status == ("dead" if attempt == 3 else "retry")
        waits += rows(
            live.admin,
            "SELECT round(extract(epoch FROM next_attempt_at - now())), length(last_error) "
            "FROM job_tiles",
        )
        with live.worker.begin() as db:
            assert queue.claim_tiles(db, "a", 1) == []  # waiting, or dead
        with live.admin.begin() as db:
            db.execute(text("UPDATE job_tiles SET next_attempt_at = now()"))
    assert [int(w[0]) for w in waits[:2]] == pytest.approx([30, 120], abs=2)
    assert waits[0][1] == 500


def test_a_late_worker_cannot_overwrite_the_new_owner(live: Any) -> None:
    add_job(live.admin, TILES[:1])
    with live.worker.begin() as db:
        (old,) = queue.claim_tiles(db, "a", 1, lease_s=-1)
    with live.worker.begin() as db:
        assert queue.reap(db) == 1
        (new,) = queue.claim_tiles(db, "b", 1)
    with live.worker.begin() as db:
        assert not queue.finish_tile(db, old, "a", output())
        assert queue.fail_tile(db, old, "a", "late") is None
        assert queue.release(db, "a") == 0
        assert queue.finish_tile(db, new, "b", output())
    assert rows(live.admin, "SELECT status, attempts FROM job_tiles") == [("done", 2)]


def test_a_tile_that_kills_every_worker_ends_dead(live: Any) -> None:
    add_job(live.admin, TILES[:1])
    for _ in range(3):
        with live.worker.begin() as db:
            assert len(queue.claim_tiles(db, "a", 1, lease_s=-1)) == 1
            queue.reap(db)
    assert rows(live.admin, "SELECT status, attempts FROM job_tiles") == [("dead", 3)]


def test_a_live_lease_is_left_alone(live: Any) -> None:
    add_job(live.admin, TILES[:1])
    with live.worker.begin() as db:
        queue.claim_tiles(db, "a", 1)
        assert queue.reap(db) == 0


def test_a_tile_is_reserved_for_3_minutes_and_a_merge_for_10(live: Any) -> None:
    """Only tiles are renewed (ADR 0045), so a merge needs a lease that covers all of it."""
    add_job(live.admin, TILES[:1])
    left = "SELECT round(extract(epoch FROM {} - now())) FROM {}"
    with live.worker.connect() as db:
        worker = Worker(live.worker, "unused")
        (task,) = queue.claim_group(db, "a", worker.lease_s)
        assert db.scalar(text(left.format("lease_until", "job_tiles"))) == 180
        assert queue.finish_tile(db, task, "a", output())
        assert queue.claim_merge(db) is not None
        assert db.scalar(text(left.format("merge_lease_until", "jobs"))) == 600
    assert worker.reap_every_s * 3 <= worker.lease_s
    assert loop.MERGE_TIMEOUT_S < queue.MERGE_LEASE_S
    assert 2 * loop.EXPOSURE_TIMEOUT_MS / 1000 < queue.MERGE_LEASE_S


def test_a_short_tile_lease_does_not_shorten_the_merge(live: Any) -> None:
    add_job(live.admin, TILES[:1])
    seen = []

    def slow_merge(spec: MergeSpec) -> MergeOutput:
        left = "SELECT merge_lease_until > now() + interval '9 min' FROM jobs"
        seen.extend(rows(live.admin, left))
        return merged(spec)

    worker = Worker(
        live.worker, "unused", run_tile=lambda *_: output(), run_merge=slow_merge, lease_s=5
    )
    run_until(live, worker, lambda: job_status(live) == ["succeeded"])
    assert seen == [(True,)]


def test_results_and_composites_are_stored_and_offered_again(live: Any) -> None:
    add_job(live.admin, TILES[:1])
    made = CachedComposite("s1", PRE, 105, "c/a.tif", None, False, PRE.end)
    mixed = CachedComposite("s1", POST, None, "c/b.tif", None, True, POST.end)
    for _ in range(2):  # the same key again updates the rows
        with live.worker.begin() as db:
            (task,) = queue.claim_tiles(db, "a", 1)
            assert queue.finish_tile(db, task, "a", output(composites=(made, mixed)))
        add_job(live.admin, TILES[:1])
    assert len(rows(live.admin, "SELECT 1 FROM composites")) == 2
    assert len(rows(live.admin, "SELECT 1 FROM tile_results")) == 1
    with live.worker.begin() as db:
        (task,) = queue.claim_tiles(db, "a", 1)
    assert set(task.cached) == {made, mixed}


def test_merge_waits_for_every_tile_and_runs_once(live: Any) -> None:
    job = add_job(live.admin, TILES[:2])
    with live.worker.begin() as db:
        one, two = queue.claim_tiles(db, "a", 2)
        queue.finish_tile(db, one, "a", output(newest=date(2025, 9, 10)))
        assert queue.claim_merge(db) is None
        queue.finish_tile(db, two, "a", output())
    with live.worker.begin() as db:
        task = queue.claim_merge(db)
        assert queue.claim_merge(db) is None
    assert task is not None
    assert (task.job_id, len(task.tiles), task.dead, task.missing) == (job, 2, 0, 0)
    with live.worker.begin() as db:
        assert queue.store_merge(db, task, merged(None))  # type: ignore[arg-type]
        assert queue.finish_job(db, task)
        assert not queue.store_merge(db, task, merged(None))  # type: ignore[arg-type]
        assert not queue.finish_job(db, task)
    assert rows(
        live.admin, "SELECT status, s1_newest, s2_newest, finished_at > created_at FROM jobs"
    ) == [("succeeded", POST.end, date(2025, 9, 1), True)]
    stats = rows(live.admin, "SELECT class, area_km2, uncertain_km2 FROM severity_stats ORDER BY 1")
    assert stats == [(c, float(c), 0.5) for c in (1, 2, 3, 4, 5)]
    land = rows(
        live.admin, "SELECT land, class, area_km2, uncertain_km2 FROM land_stats ORDER BY 1"
    )
    assert land == [(10, 4, 3.0, 0.25), (50, 4, 1.0, 0.0)]
    assert rows(live.admin, "SELECT land_path FROM tile_results") == [("l.tif",)] * 2
    assert rows(live.admin, "SELECT forest_path FROM results") == [("jobs/x/forest.tif",)]


def test_a_merge_of_a_dead_worker_is_taken_over_then_given_up(live: Any) -> None:
    job = add_job(live.admin, TILES[:1])
    with live.worker.begin() as db:
        (task,) = queue.claim_tiles(db, "a", 1)
        queue.finish_tile(db, task, "a", output())
    for attempt in (1, 2, 3):
        with live.worker.begin() as db:
            merge = queue.claim_merge(db, lease_s=-1)
        assert merge is not None
        assert merge.attempt == attempt
    with live.worker.begin() as db:
        assert queue.claim_merge(db) is None
        assert queue.reap(db) == 1
    assert rows(live.admin, "SELECT id, status FROM jobs") == [(job, "failed")]


def run_until(live: Any, worker: Worker, done: Callable[[], bool], seconds: float = 30) -> None:
    thread = Thread(target=worker.run)
    thread.start()
    end = time.monotonic() + seconds
    try:
        while time.monotonic() < end and not done():
            time.sleep(0.1)
    finally:
        worker.stop.set()  # otherwise the tests never end
    thread.join(20)
    assert not thread.is_alive()


def job_status(live: Any) -> list[str]:
    return sorted(r[0] for r in rows(live.admin, "SELECT status FROM jobs"))


def test_the_worker_finishes_jobs(live: Any) -> None:
    """One job succeeds, one loses a tile, one loses all, and one was fully cached."""
    whole = add_job(live.admin)
    bad = {"32622-0140-2071", "32622-0141-2071", "32622-0142-2071"}
    some = add_job(live.admin, ["32622-0139-2071", "32622-0140-2071"])
    none = add_job(live.admin, ["32622-0141-2071", "32622-0142-2071"])
    with live.admin.begin() as db:
        db.execute(
            text("UPDATE job_tiles SET attempts = 2 WHERE tile_id = ANY(:t)"), {"t": list(bad)}
        )

    def tile(spec: TileSpec, _: str) -> TileOutput:
        if spec.tile_id in bad:
            raise RuntimeError("no images from https://x/y.tif?sig=secret-signature")
        return output()

    worker = Worker(live.worker, "unused", run_tile=tile, run_merge=merged)
    ends = {"succeeded", "partial", "failed"}
    run_until(live, worker, lambda: set(job_status(live)) <= ends)
    assert dict(rows(live.admin, "SELECT id, status FROM jobs")) == {
        whole: "succeeded",
        some: "partial",
        none: "failed",
    }
    errors = rows(live.admin, "SELECT last_error FROM job_tiles WHERE last_error IS NOT NULL")
    assert len(errors) == 3
    assert all("secret-signature" not in e[0] for e in errors)

    cached = add_job(live.admin, status="done")
    run_until(
        live,
        Worker(live.worker, "unused", run_tile=tile, run_merge=merged),
        lambda: "queued" not in job_status(live) and "merging" not in job_status(live),
    )
    assert dict(rows(live.admin, "SELECT id, status FROM jobs"))[cached] == "succeeded"


class Notes:
    """Instead of the queue in Azure."""

    def __init__(self, broken: bool = False) -> None:
        self.left = ["first"]
        self.broken = broken

    def notes(self) -> list[str]:
        if self.broken:
            raise WakeError("HTTP 503")
        return list(self.left)

    def drop(self, notes: list[str]) -> None:
        self.left = [n for n in self.left if n not in notes]


def test_the_worker_may_sleep_only_when_all_jobs_are_over(live: Any) -> None:
    """The notes in the queue keep it awake."""
    add_job(live.admin)
    wake: Any = Notes()
    seen = []

    def tile(_: TileSpec, __: str) -> TileOutput:
        seen.append(list(wake.left))
        time.sleep(0.2)
        return output()

    worker = Worker(
        live.worker, "unused", run_tile=tile, run_merge=merged, wake=wake, reap_every_s=0.1
    )
    run_until(live, worker, lambda: wake.left == [])
    assert wake.left == []
    assert job_status(live) == ["succeeded"]
    assert seen == [["first"]] * len(TILES)


def test_a_note_that_comes_later_stays(live: Any) -> None:
    """It can belong to a job that was stored after the worker looked."""

    class Late(Notes):
        def notes(self) -> list[str]:
            found = super().notes()
            self.left.append("second")
            return found

    wake: Any = Late()
    Worker(live.worker, "unused", wake=wake)._rest()
    assert wake.left == ["second"]


def test_a_problem_with_the_queue_does_not_stop_the_work(live: Any) -> None:
    add_job(live.admin)
    wake: Any = Notes(broken=True)
    worker = Worker(
        live.worker,
        "unused",
        run_tile=lambda *_: output(),
        run_merge=merged,
        wake=wake,
        reap_every_s=0.1,
    )
    run_until(live, worker, lambda: job_status(live) == ["succeeded"])
    assert job_status(live) == ["succeeded"]


def test_stopping_gives_tasks_back_at_once(live: Any) -> None:
    add_job(live.admin, TILES[:2])
    release = multiprocessing.get_context("spawn").Event()

    def slow(_: TileSpec, __: str) -> TileOutput:
        release.wait(3)
        return output()

    worker = Worker(live.worker, "unused", run_tile=slow, run_merge=merged)
    running = "SELECT count(*) FROM job_tiles WHERE status = 'claimed'"
    run_until(live, worker, lambda: rows(live.admin, running) == [(2,)])
    assert rows(live.admin, "SELECT status, attempts FROM job_tiles") == [("retry", 0)] * 2


def test_a_stopped_job_ends_and_the_next_one_starts(live: Any) -> None:
    stopped = add_job(live.admin, TILES[:2])

    def tile(spec: TileSpec, job: str) -> TileOutput:
        if job == str(stopped):
            time.sleep(2)
        return output()

    def stop_it() -> None:
        while rows(live.admin, running) != [(2,)]:
            time.sleep(0.05)
        with live.admin.begin() as db:  # what the API does
            db.execute(text("UPDATE job_tiles SET status = 'cancelled', lease_until = NULL"))
            db.execute(text("UPDATE jobs SET status = 'cancelled', finished_at = now()"))
        add_job(live.admin, TILES[:1])

    running = "SELECT count(*) FROM job_tiles WHERE status = 'claimed'"
    user = Thread(target=stop_it)
    user.start()
    worker = Worker(live.worker, "unused", slots=1, run_tile=tile, run_merge=merged)
    run_until(live, worker, lambda: job_status(live) == ["cancelled", "succeeded"])
    user.join()
    assert job_status(live) == ["cancelled", "succeeded"]
    # What was still being worked on is thrown away.
    assert rows(
        live.admin, "SELECT DISTINCT status FROM job_tiles WHERE job_id = :job", job=stopped
    ) == [("cancelled",)]
    assert len(rows(live.admin, "SELECT 1 FROM tile_results")) == 1


def remove_jobs(live: Any, *jobs: uuid.UUID, age: str = "1 minute") -> None:
    """What the API does when somebody deletes their account."""
    with live.admin.begin() as db:
        for job in jobs:
            db.execute(
                text(
                    "INSERT INTO removed_jobs (job_id, created_at) "
                    "VALUES (:job, now() - CAST(:age AS interval))"
                ),
                {"job": job, "age": age},
            )
        db.execute(text("DELETE FROM users"))


def write_map(folder: Path, job: uuid.UUID) -> Path:
    file = folder / job_path(str(job), "best")
    file.parent.mkdir(parents=True)
    file.write_bytes(b"a map")
    return file


REMOVED = "SELECT files_removed FROM removed_jobs"


def test_the_worker_removes_the_files_of_removed_jobs(live: Any, tmp_path: Path) -> None:
    gone, other = uuid.uuid4(), uuid.uuid4()
    file, kept = write_map(tmp_path, gone), write_map(tmp_path, other)
    remove_jobs(live, gone)
    wake: Any = Notes()
    Worker(live.worker, str(tmp_path), wake=wake)._rest()
    assert not file.parent.exists()
    assert kept.exists()
    assert rows(live.admin, REMOVED) == [(True,)]  # it still counts towards the daily limit
    assert wake.left == []


def test_old_removed_jobs_are_forgotten(live: Any, tmp_path: Path) -> None:
    remove_jobs(live, uuid.uuid4(), age="25 hours")
    Worker(live.worker, str(tmp_path))._rest()
    assert rows(live.admin, REMOVED) == []


def test_files_that_cannot_be_removed_do_not_keep_the_worker_awake(
    live: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Awake costs money. It tries again when it is woken for something else."""

    def broken(*_: Any) -> None:
        raise PermissionError

    job = uuid.uuid4()
    write_map(tmp_path, job)
    remove_jobs(live, job)
    wake: Any = Notes()
    worker = Worker(live.worker, str(tmp_path), wake=wake)
    with monkeypatch.context() as patch:
        patch.setattr(FolderStorage, "remove_job", broken)
        worker._rest()
    assert rows(live.admin, REMOVED) == [(False,)]
    assert wake.left == []
    worker._rest()
    assert rows(live.admin, REMOVED) == [(True,)]


def test_a_removed_job_stops_before_its_files_go(live: Any, tmp_path: Path) -> None:
    """Its last file could otherwise be written after the others were removed."""
    job = add_job(live.admin, TILES[:2])
    seen = []

    def tile(_: TileSpec, name: str) -> TileOutput:
        if not seen:
            remove_jobs(live, job)
        seen.append(name)
        time.sleep(1.5)  # several rounds of the worker
        assert rows(live.admin, REMOVED) == [(False,)]
        write_map(tmp_path, job)
        return output()

    wake: Any = Notes()
    worker = Worker(live.worker, str(tmp_path), slots=1, run_tile=tile, wake=wake, reap_every_s=0.1)
    run_until(live, worker, lambda: rows(live.admin, REMOVED) == [(True,)] and not wake.left)
    assert len(seen) == 1  # the second tile was not started
    assert rows(live.admin, REMOVED) == [(True,)]
    assert not (tmp_path / "jobs" / str(job)).exists()
    assert wake.left == []


def _hang(_: TileSpec, __: str) -> TileOutput:
    time.sleep(600)
    raise AssertionError


def _doomed_worker(url: str) -> None:
    engine = create_db_engine(url)  # type: ignore[arg-type]
    Worker(engine, "unused", run_tile=_hang, run_merge=merged, lease_s=2).run()


def test_a_killed_worker_loses_no_task(live: Any) -> None:
    """T-5.7: kill a worker in the middle of its tasks, and another one completes them."""
    job = add_job(live.admin)
    process = multiprocessing.get_context("spawn").Process(
        target=_doomed_worker, args=(live.worker.url,), daemon=True
    )
    process.start()
    claimed = "SELECT count(*) FROM job_tiles WHERE status = 'claimed'"
    end = time.monotonic() + 60
    while rows(live.admin, claimed) != [(4,)] and time.monotonic() < end:
        time.sleep(0.1)
    assert rows(live.admin, claimed) == [(4,)]
    process.kill()  # no chance to clean up
    process.join()

    other = Worker(
        live.worker,
        "unused",
        run_tile=lambda _spec, _job: output(),
        run_merge=merged,
        reap_every_s=0.5,
    )
    run_until(live, other, lambda: job_status(live) == ["succeeded"])
    assert rows(live.admin, "SELECT id, status FROM jobs") == [(job, "succeeded")]
    assert rows(live.admin, "SELECT DISTINCT status, attempts FROM job_tiles") == [("done", 2)]


def test_the_worker_refuses_the_admin_login(live: Any) -> None:
    with pytest.raises(RuntimeError, match="admin"):
        refuse_admin(live.admin)
    refuse_admin(live.worker)


# Exposure (spec §8.2)


def add_assets(admin: Engine) -> None:
    """Buildings of 10 x 10 m and one road along y = 5000, in metres from X0, Y0."""
    with admin.begin() as db:
        db.execute(text("TRUNCATE assets_buildings, assets_roads"))
        for name, source, x in (
            ("low", "osm", 100),
            ("next to high", "osm", 495),  # the 10 m buffer reaches the High square
            ("low and unknown", "msft", 295),
            ("unknown and moderate", "osm", 395),
            ("outside", "osm", 5000),
        ):
            db.execute(
                text(
                    "INSERT INTO assets_buildings (source, source_id, source_date, geom) VALUES "
                    "(:source, :name, :day, ST_Multi(ST_Transform(ST_MakeEnvelope("
                    ":x, :y, :x + 10, :y + 10, 32622), 4326)))"
                ),
                {
                    "source": source,
                    "name": name,
                    "day": date(2026, 12, 23) if source == "osm" else date(2019, 5, 8),
                    "x": X0 + x,
                    "y": Y0 + 50,
                },
            )
        db.execute(
            text(
                "INSERT INTO assets_roads (osm_id, highway, source_date, geom) VALUES (7, "
                "'residential', '2026-12-23', ST_Transform(ST_SetSRID(ST_MakeLine("
                "ST_MakePoint(:a, :y), ST_MakePoint(:b, :y)), 32622), 4326))"
            ),
            {"a": X0 - 1000, "b": X0 + 5000, "y": Y0 + 20},
        )


X0, Y0 = 337_000, 5_290_000  # inside the area of add_job


def squares() -> list[tuple[int, bytes]]:
    """Low, unknown, moderate and high side by side: 300, 100, 100 and 200 m wide, 100 m high."""
    to_lonlat = Transformer.from_crs(32622, 4326, always_xy=True)
    found = []
    for value, start, end in ((2, 0, 300), (5, 300, 400), (3, 400, 500), (4, 510, 710)):
        shape = box(X0 + start, Y0, X0 + end, Y0 + 100)
        lonlat = shapely.transform(shape, lambda xy: np.column_stack(to_lonlat.transform(*xy.T)))
        found.append((value, shapely.to_wkb(lonlat)))
    return found


def merge_with(live: Any, polygons: list[tuple[int, bytes]]) -> uuid.UUID:
    job = add_job(live.admin, TILES[:1], status="pending")

    def run_merge(spec: MergeSpec) -> MergeOutput:
        return replace(merged(spec), polygons=polygons)

    worker = Worker(
        live.worker, "unused", run_tile=lambda _spec, _job: output(), run_merge=run_merge
    )
    run_until(live, worker, lambda: job_status(live) == ["succeeded"])
    assert job_status(live) == ["succeeded"]
    return job


def test_buildings_get_the_most_serious_class_within_10_m(live: Any) -> None:
    add_assets(live.admin)
    job = merge_with(live, squares())
    found = rows(
        live.admin,
        "SELECT b.source_id, a.class, a.source FROM affected_assets a JOIN assets_buildings b "
        "ON b.id = a.asset_id WHERE a.asset_type = 'building' AND job_id = :job ORDER BY 1",
        job=job,
    )
    assert found == [
        ("low", 2, "osm"),
        ("low and unknown", 5, "msft"),  # unknown is more serious than Low
        ("next to high", 4, "osm"),
        ("unknown and moderate", 3, "osm"),
    ]
    roads = rows(
        live.admin,
        "SELECT class, length_km FROM affected_assets WHERE asset_type = 'road' ORDER BY 1",
    )
    assert [c for c, _ in roads] == [2, 3, 4, 5]
    assert [km for _, km in roads] == pytest.approx([0.3, 0.1, 0.2, 0.1], rel=2e-3)
    assert rows(live.admin, "SELECT exposure, osm_date, msft_date FROM results") == [
        ("available", date(2026, 12, 23), date(2019, 5, 8))
    ]


def test_without_asset_data_the_result_says_so(live: Any) -> None:
    with live.admin.begin() as db:
        db.execute(text("TRUNCATE assets_buildings, assets_roads"))
    merge_with(live, squares())
    assert rows(live.admin, "SELECT exposure FROM results") == [("no_assets",)]


def test_a_failed_exposure_step_keeps_the_map(live: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object) -> str:
        raise OperationalError("x", {}, Exception())

    monkeypatch.setattr(loop, "find_affected", broken)
    monkeypatch.setattr(queue, "BACKOFF_S", (0, 0, 0))
    merge_with(live, squares())
    assert rows(live.admin, "SELECT exposure FROM results") == [("failed",)]
    assert rows(live.admin, "SELECT merge_attempts, error FROM jobs") == [(3, None)]


# Recovery (spec §8.4)


def test_a_recovery_job_from_queue_to_series(live: Any) -> None:
    parent = merge_with(live, squares())
    with live.admin.begin() as db:
        job = db.scalars(
            text(
                "INSERT INTO jobs (user_id, job_type, parent_job_id, geom, epsg, fire_start, "
                "sensors, pipeline_version) SELECT user_id, 'recovery', id, geom, epsg, "
                "fire_start, ARRAY['s2'], pipeline_version FROM jobs WHERE id = :p RETURNING id"
            ),
            {"p": parent},
        ).one()
        for year in (2026, 2027):
            for tile in TILES[:2]:
                db.execute(
                    text("INSERT INTO job_tiles (job_id, tile_id, year) VALUES (:j, :t, :y)"),
                    {"j": job, "t": tile, "y": year},
                )
        db.execute(
            text(
                "INSERT INTO fires (source, source_id, year, area_ha, dates_disagree, prescribed, "
                "ecozone, geom) SELECT 'nbac', y::text, y, 100, false, false, '', "
                "ST_Multi(ST_MakeEnvelope(-54, 47, -52, 49, 4326)) FROM unnest(ARRAY[2025, 2027]) y"
            )
        )
    seen: list[RecoverySpec] = []

    def tile(spec: TileSpec | RecoverySpec, _: str) -> RecoveryOutput:
        assert isinstance(spec, RecoverySpec)
        seen.append(spec)
        n = 1.0 if spec.year == 2026 else 2.0
        groups = {0: Sums(1000, 1000, 800, 600), 4: Sums(100, 50, 10 * n, 15 * n)}
        path = f"tiles/{spec.tile_id}/{spec.year}/nbr.tif"
        return RecoveryOutput(groups, date(spec.year, 9, 1), nbr_path=path)

    asked: list[RecoveryMapSpec] = []

    def maps(spec: RecoveryMapSpec) -> dict[int, str]:
        asked.append(spec)
        return {part.year: f"jobs/r/recovery-{part.year}.tif" for part in spec.years}

    run_until(
        live,
        Worker(live.worker, "unused", run_tile=tile, run_merge=merged, run_maps=maps),
        lambda: job_status(live) == ["succeeded"] * 2,
    )
    assert {s.burn_map for s in seen} == {"jobs/x/best.tif"}
    assert {(s.year, len(s.fires)) for s in seen} == {(2026, 1), (2027, 2)}  # not future fires
    query = (
        "SELECT year, class, round(ndvi_mean::numeric, 2)::float, round(nbr_mean::numeric, 2)"
        "::float, control_nbr_mean, valid_fraction FROM recovery ORDER BY 1, 2"
    )
    assert rows(live.admin, query) == [
        (2026, 4, 0.2, 0.3, 0.6, 0.5),
        (2027, 4, 0.4, 0.6, 0.6, 0.5),
    ]
    newest = rows(live.admin, "SELECT s2_newest FROM jobs WHERE job_type = 'recovery'")
    assert newest == [(date(2027, 9, 1),)]
    (spec,) = asked
    assert [(p.year, p.control_nbr, len(p.tiles)) for p in spec.years] == [
        (2026, 0.6, 2),
        (2027, 0.6, 2),
    ]
    assert rows(live.admin, "SELECT job_id, year, path FROM recovery_maps ORDER BY year") == [
        (job, 2026, "jobs/r/recovery-2026.tif"),
        (job, 2027, "jobs/r/recovery-2027.tif"),
    ]
