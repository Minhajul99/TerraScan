"""The queue and the worker with a real database (spec §10.3, T-5.7)."""

import multiprocessing
import os
import time
import uuid
from collections.abc import Callable
from datetime import date
from threading import Thread
from typing import Any

import pytest
from sqlalchemy import Engine, text

from terrascan.db.engine import create_db_engine
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.pipeline.windows import Window
from terrascan.worker import queue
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
        pre_fallback=False,
        mixed_geometry=False,
        s1_newest=newest,
        s2_newest=date(2025, 9, 1),
        new_composites=composites,
        cached_composites=0,
        seconds=0.1,
    )


def merged(_: MergeSpec) -> MergeOutput:
    layers = ("severity", "radar", "best", "source")
    return MergeOutput(
        {name: f"jobs/x/{name}.tif" for name in layers},  # type: ignore[misc]
        {c: (c * 1.0, 0.5) for c in (1, 2, 3, 4, 5)},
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
        assert queue.finish_merge(db, task, merged(None))  # type: ignore[arg-type]
        assert not queue.finish_merge(db, task, merged(None))  # type: ignore[arg-type]
    assert rows(
        live.admin, "SELECT status, s1_newest, s2_newest, finished_at > created_at FROM jobs"
    ) == [("succeeded", POST.end, date(2025, 9, 1), True)]
    stats = rows(live.admin, "SELECT class, area_km2, uncertain_km2 FROM severity_stats ORDER BY 1")
    assert stats == [(c, float(c), 0.5) for c in (1, 2, 3, 4, 5)]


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
    while time.monotonic() < end and not done():
        time.sleep(0.1)
    worker.stop.set()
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
    with pytest.raises(RuntimeError, match="superuser"):
        refuse_admin(live.admin)
    refuse_admin(live.worker)
