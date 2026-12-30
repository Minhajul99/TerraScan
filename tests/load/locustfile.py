"""One scenario for each target of spec §13 that is about speed or load (T-9.4).

tests/load/run.py starts these against a TerraScan of their own. Never run them against the
website: it has limits per day, and the worker costs money.
"""

# ruff: noqa: S311 - the random numbers only choose what to look at

import math
import random
import time
from typing import Any

import gevent
from gevent.event import Event
from locust import HttpUser, constant, events, task
from locust.env import Environment

COLD, REPEAT, QUEUED = "job: 100 km2, nothing cached", "job: same request again", "job: queued"
TILE = "map tile"
# The share of the runs that has to be faster than the limit in seconds.
TARGETS = {COLD: (0.5, 300.0), REPEAT: (0.95, 2.0), TILE: (0.95, 2.0)}
OPEN = ("queued", "running", "merging", "exposure")

# The middle, the first and the last day of large NL fires.
FIRES = [
    (-53.146, 47.861, "2025-08-03", "2025-08-25"),
    (-55.739, 48.601, "2022-07-24", "2022-08-08"),
    (-67.203, 52.947, "2024-07-08", "2024-07-14"),
    (-62.944, 54.831, "2024-06-14", "2024-06-24"),
    (-64.794, 52.456, "2024-06-20", "2024-06-26"),
]


def square(lon: float, lat: float, km: float) -> dict[str, Any]:
    """A square area with sides of km around a point."""
    dy = km / 2 / 111.2
    dx = dy / math.cos(math.radians(lat))
    corners = [(-dx, -dy), (dx, -dy), (dx, dy), (-dx, dy), (-dx, -dy)]
    return {"type": "Polygon", "coordinates": [[[lon + x, lat + y] for x, y in corners]]}


class Mapper(HttpUser):
    """Somebody who asks for burn maps."""

    abstract = True
    finished = False
    wait_time = constant(0)

    def request_for(self, fire: tuple[float, float, str, str], km: float) -> dict[str, Any]:
        lon, lat, start, end = fire
        dates = {"fire_start": start, "fire_end": end}
        found = self.client.post("/windows/suggest", json=dates).json()
        area = square(lon, lat, km)
        return {"geometry": area, "fire_start": start, "pre": found["pre"], "post": found["post"]}

    def run_job(self, body: dict[str, Any], name: str | None) -> dict[str, Any]:
        """Start a job and wait for its map. The time goes into the statistics as name."""
        started = time.perf_counter()
        job = self.client.post("/jobs", json=body).json()
        while job["status"] in OPEN:
            gevent.sleep(0.1 if time.perf_counter() - started < 10 else 1)
            job = self.client.get(f"/jobs/{job['id']}", name="/jobs/[id]").json()
        problem = None
        if job["status"] != "succeeded" or job["tiles_done"] != job["tiles_total"]:
            problem = RuntimeError(f"{job['status']}, {job['tiles_failed']} squares failed")
        if name or problem:
            taken = (time.perf_counter() - started) * 1000
            self.environment.events.request.fire(
                request_type="", name=name or "preparation", response_time=taken,
                response_length=0, exception=problem, context={},
            )  # fmt: skip
        return job  # type: ignore[no-any-return]

    def finish(self) -> None:
        Mapper.finished = True
        # Not from here: quit() stops all users, and this is one of them.
        gevent.spawn(self.environment.runner.quit)


class Cold(Mapper):
    """100 km2 where nothing is cached, for five fires one after the other."""

    @task
    def run_all(self) -> None:
        for fire in FIRES:
            job = self.run_job(self.request_for(fire, 10), COLD)
            print(fire[2], job["tiles_total"], "squares,", job["seconds"], "s", flush=True)
        self.finish()


class Repeat(Mapper):
    """The same 100 km2 again and again."""

    @task
    def run_all(self) -> None:
        body = self.request_for(FIRES[0], 10)
        self.run_job(body, None)
        for _ in range(30):
            self.run_job(body, REPEAT)
        self.finish()


class Queue(Mapper):
    """Twelve users start a small map at the same moment. Every one must be finished."""

    waiting = 0
    done = 0
    go = Event()

    @task
    def run_one(self) -> None:
        cls = type(self)
        place = cls.waiting
        cls.waiting += 1
        lon, lat, *dates = FIRES[1]
        body = self.request_for((lon + 0.04 * (place % 4), lat + 0.03 * (place // 4), *dates), 2)
        everybody = self.environment.parsed_options.num_users
        if cls.waiting == everybody:
            cls.go.set()
        cls.go.wait()
        self.run_job(body, QUEUED)
        cls.done += 1
        if cls.done == everybody:
            print("finished:", cls.done, "of", everybody, flush=True)
            self.finish()
        Event().wait()  # only one map for each user


class Readers(Mapper):
    """Twenty users who look at the same map for a minute."""

    wait_time = constant(0.5)
    job: dict[str, Any] | None = None
    ready = Event()
    chosen = False

    def on_start(self) -> None:
        cls = type(self)
        if not cls.chosen:
            cls.chosen = True
            cls.job = self.run_job(self.request_for(FIRES[0], 10), None)
            self.environment.stats.reset_all()
            gevent.spawn_later(60, self.finish)
            cls.ready.set()
        cls.ready.wait()

    @task(8)
    def map_tile(self) -> None:
        assert self.job is not None
        zoom = random.choice([11, 12, 13, 14])
        lon = FIRES[0][0] + random.uniform(-0.06, 0.06)
        lat = FIRES[0][1] + random.uniform(-0.04, 0.04)
        x = int((lon + 180) / 360 * 2**zoom)
        y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 2**zoom)
        layer = random.choice(["best", "severity", "radar", "before", "after"])
        self.client.get(f"/jobs/{self.job['id']}/layers/{layer}/tiles/{zoom}/{x}/{y}", name=TILE)

    @task(1)
    def numbers(self) -> None:
        assert self.job is not None
        self.client.get(f"/jobs/{self.job['id']}", name="/jobs/[id]")
        self.client.get(f"/jobs/{self.job['id']}/severity", name="/jobs/[id]/severity")


@events.quitting.add_listener
def compare(environment: Environment, **_: Any) -> None:
    """Print what the scenario reached, and end with 1 when it missed a target."""
    if not Mapper.finished:
        print("NOT FINISHED: the scenario stopped early")
        environment.process_exit_code = 1
    for entry in environment.stats.entries.values():
        if entry.name not in TARGETS:
            continue
        share, limit = TARGETS[entry.name]
        reached = entry.get_response_time_percentile(share) / 1000
        good = reached < limit and entry.num_failures == 0
        print(
            f"TARGET {'met' if good else 'MISSED'}: {entry.name}: {share:.0%} within "
            f"{reached:.2f} s, target {limit:g} s, {entry.num_requests} runs"
        )
        if not good:
            environment.process_exit_code = 1
