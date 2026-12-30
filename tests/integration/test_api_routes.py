"""The routes with a real database and real tokens of a test issuer (spec §12, §15.2)."""

import base64
import json
import os
import re
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from itertools import groupby
from pathlib import Path
from threading import Thread
from typing import Any

import httpx
import jwt
import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from odc.geo.geobox import GeoBox
from rasterio.io import MemoryFile
from shapely.geometry import Polygon, box
from sqlalchemy import func, select, table, text

from terrascan.api import events, maps
from terrascan.api.auth import TokenVerifier
from terrascan.api.main import create_app
from terrascan.api.settings import ApiSettings
from terrascan.api.wording import DISCLAIMER
from terrascan.pipeline.storage import FolderStorage
from terrascan.pipeline.version import PIPELINE_VERSION
from terrascan.worker import queue

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("TERRASCAN_DATABASE_URL"),
        reason="TERRASCAN_DATABASE_URL not set (copy .env.example to .env)",
    ),
]

ISSUER, AUDIENCE = "https://issuer.test/v2.0", "terrascan-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
AREA = {
    "type": "Polygon",
    "coordinates": [
        [[-53.2, 47.75], [-53.14, 47.75], [-53.14, 47.79], [-53.2, 47.79], [-53.2, 47.75]]
    ],
}
JOB = {
    "geometry": AREA,
    "fire_start": "2025-08-03",
    "pre": {"start": "2025-06-19", "end": "2025-08-02"},
    "post": {"start": "2025-08-20", "end": "2025-09-19"},
}
PNG = b"\x89PNG fake"
API = "/api/v1"


class OneKey:
    def find(self, kid: str) -> Any:
        return KEY.public_key() if kid == "k1" else None


def sign_in(name: str, seconds: float = 600) -> dict[str, str]:
    now = time.time()
    claims = {"iss": ISSUER, "aud": AUDIENCE, "oid": name, "nbf": now - 60, "exp": now + seconds}
    token = jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})
    return {"Authorization": f"Bearer {token}"}


ALICE, BOB = sign_in("alice"), sign_in("bob")


class FakeService:
    """Remembers what the API asked for."""

    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []
        self.answer = httpx.Response(200, content=PNG, headers={"content-type": "image/png"})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return self.answer


@pytest.fixture
def explainer() -> FakeService:
    return FakeService()


@pytest.fixture
def files(tmp_path: Path) -> FolderStorage:
    """The files of finished jobs: high severity everywhere, and a grey photo."""
    storage = FolderStorage(tmp_path)
    where = GeoBox.from_bbox((335_000, 5_285_000, 345_000, 5_300_000), "EPSG:32622", resolution=50)
    maps = ["jobs/x/best.tif", "jobs/x/forest.tif", "jobs/r/recovery-2026.tif", "x.tif"]
    for path in maps:
        storage.write_raster(path, np.full((1, *where.shape), 4, np.uint8), where, nodata=0)
    photo = np.full((3, *where.shape), 100, np.uint8)
    storage.write_raster("jobs/x/after.tif", photo, where, nodata=0)
    return storage


@pytest.fixture
def make_app(live: Any, files: FolderStorage, explainer: FakeService) -> Callable[..., FastAPI]:
    def make(**limits: int) -> FastAPI:
        settings = ApiSettings.model_validate(
            {
                "ENV": "local",
                "TERRASCAN_API_DATABASE_URL": live.api_url.render_as_string(hide_password=False),
                "TERRASCAN_AUTH_ISSUER": ISSUER,
                "TERRASCAN_AUTH_AUDIENCE": AUDIENCE,
                "TERRASCAN_AUTH_JWKS_URL": "https://issuer.test/keys",
                "TERRASCAN_REQUESTS_PER_MINUTE": 100_000,
                **limits,
            }
        )
        app = create_app(settings)
        app.state.verifier = TokenVerifier(ISSUER, AUDIENCE, OneKey())
        app.state.storage = files
        app.state.explainer = httpx.AsyncClient(
            transport=httpx.MockTransport(explainer), base_url="http://explain"
        )
        return app

    return make


@pytest.fixture
def api(make_app: Callable[..., FastAPI]) -> Iterator[TestClient]:
    with TestClient(make_app()) as client:
        yield client


def code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def finish(live: Any, job: str, radar: bool = True) -> None:
    """What the worker would write."""
    values = {"job": job, "radar": "jobs/x/radar.tif" if radar else None}
    with live.admin.begin() as db:
        db.execute(text("UPDATE job_tiles SET status = 'done' WHERE job_id = :job"), values)
        db.execute(
            text(
                "UPDATE jobs SET status = 'succeeded', finished_at = now(), "
                "s1_newest = '2025-09-18', s2_newest = '2025-09-12' WHERE id = :job"
            ),
            values,
        )
        db.execute(
            text(
                "INSERT INTO results (job_id, severity_path, radar_path, best_path, source_path, "
                "before_path, after_path, forest_path) "
                "VALUES (:job, 'jobs/x/severity.tif', :radar, 'jobs/x/best.tif', "
                "'jobs/x/source.tif', 'jobs/x/before.tif', 'jobs/x/after.tif', "
                "'jobs/x/forest.tif')"
            ),
            values,
        )
        db.execute(
            text(
                "INSERT INTO severity_stats (job_id, class, area_km2, uncertain_km2) "
                "SELECT :job, c, c * 1.5, 0.25 FROM generate_series(1, 5) c"
            ),
            values,
        )
        db.execute(
            text(
                "INSERT INTO land_stats (job_id, land, class, area_km2, uncertain_km2) VALUES "
                "(:job, 10, 1, 1.5, 0), (:job, 10, 4, 1, 0.25), (:job, 50, 2, 3, 0)"
            ),
            values,
        )


def store_results(live: Any, tiles: list[str], computed: str = "now()", **changes: Any) -> None:
    values = {
        "pre_start": date(2025, 6, 19),
        "pre_end": date(2025, 8, 2),
        "post_start": date(2025, 8, 20),
        "post_end": date(2025, 9, 19),
        "version": PIPELINE_VERSION,
        "photo": "p",
        "land": "l",
        "computed": datetime.now(UTC) if computed == "now()" else datetime.fromisoformat(computed),
    } | changes
    query = text(
        "INSERT INTO tile_results (tile_id, pre_start, pre_end, post_start, post_end, sensors, "
        "sev_model_version, sar_model_version, pipeline_version, severity_path, radar_path, "
        "best_path, source_path, before_path, after_path, land_path, computed_at) VALUES (:tile, "
        ":pre_start, :pre_end, :post_start, :post_end, ARRAY['s1', 's2'], 'sev-1', "
        "'sar-1', :version, 's', 'r', 'b', 'o', :photo, :photo, :land, :computed)"
    )
    with live.admin.begin() as db:
        for tile in tiles:
            db.execute(query, {"tile": tile, **values})


# Jobs


def test_start_a_job_and_read_it(live: Any, api: TestClient) -> None:
    created = api.post(f"{API}/jobs", json=JOB, headers=ALICE)
    assert created.status_code == 202
    job = created.json()
    assert (job["status"], job["tiles_done"], job["tiles_failed"]) == ("queued", 0, 0)
    assert job["tiles_total"] == len(job["tiles"]) > 1
    assert {t["status"] for t in job["tiles"]} == {"waiting"}
    assert len(job["tiles"][0]["outline"]) == 5
    assert (job["sev_model_version"], job["sar_model_version"]) == ("sev-1", "sar-1")
    assert (job["pipeline_version"], job["disclaimer"]) == (PIPELINE_VERSION, DISCLAIMER)
    assert api.get(f"{API}/jobs/{job['id']}", headers=ALICE).json() == job
    with live.worker.begin() as db:  # the worker can take it
        assert len(queue.claim_tiles(db, "w", 100)) == job["tiles_total"]


def test_only_settled_results_of_the_same_inputs_are_used_again(live: Any, api: TestClient) -> None:
    first = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    tiles = [t["tile_id"] for t in first["tiles"]]
    finish(live, first["id"])
    store_results(live, tiles[:1])
    store_results(live, tiles[1:2], computed="2025-09-22T00:00:00+00:00")  # 3 days after the end
    store_results(live, tiles[1:2], version="0.0.1")  # an older pipeline
    second = api.post(f"{API}/jobs", json=JOB, headers=ALICE)
    assert second.status_code == 202
    done = [t["tile_id"] for t in second.json()["tiles"] if t["status"] == "done"]
    assert done == tiles[:1]


def test_results_without_photos_are_made_again(live: Any, api: TestClient) -> None:
    first = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    store_results(live, [t["tile_id"] for t in first["tiles"]], photo=None)
    second = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    assert second["tiles_done"] == 0


def test_results_without_the_kind_of_land_are_made_again(live: Any, api: TestClient) -> None:
    first = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    store_results(live, [t["tile_id"] for t in first["tiles"]], land=None)
    second = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    assert second["tiles_done"] == 0


def test_a_job_that_is_fully_cached_answers_200(live: Any, api: TestClient) -> None:
    first = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    store_results(live, [t["tile_id"] for t in first["tiles"]])
    second = api.post(f"{API}/jobs", json=JOB, headers=BOB)
    assert second.status_code == 200
    assert second.json()["tiles_done"] == second.json()["tiles_total"]
    with live.worker.begin() as db:
        merge = queue.claim_merge(db)  # only the merge is left
    assert merge is not None
    assert str(merge.job_id) == second.json()["id"]


def test_one_sensor_uses_one_model(api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB | {"sensors": ["s1"]}, headers=ALICE).json()
    assert (job["sev_model_version"], job["sar_model_version"]) == (None, "sar-1")


def test_no_active_model_means_no_job(live: Any, api: TestClient) -> None:
    with live.admin.begin() as db:
        db.execute(text("UPDATE model_versions SET active = false WHERE kind = 'sev'"))
    assert code(api.post(f"{API}/jobs", json=JOB, headers=ALICE)) == (503, "no_model")
    with live.admin.begin() as db:
        assert db.scalars(text("SELECT count(*) FROM jobs")).one() == 0


def test_at_most_two_jobs_at_once(live: Any, api: TestClient) -> None:
    first = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    assert api.post(f"{API}/jobs", json=JOB, headers=ALICE).status_code == 202
    assert code(api.post(f"{API}/jobs", json=JOB, headers=ALICE)) == (429, "too_many_running")
    assert api.post(f"{API}/jobs", json=JOB, headers=BOB).status_code == 202
    finish(live, first["id"])
    assert api.post(f"{API}/jobs", json=JOB, headers=ALICE).status_code == 202


def test_parallel_requests_cannot_pass_the_limit(make_app: Callable[..., FastAPI]) -> None:
    with TestClient(make_app()) as api:
        api.get(f"{API}/areas", headers=ALICE)  # creates the user
        found: list[int] = []
        threads = [
            Thread(
                target=lambda: found.append(
                    api.post(f"{API}/jobs", json=JOB, headers=ALICE).status_code
                )
            )
            for _ in range(5)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert sorted(found) == [202, 202, 429, 429, 429]


def test_daily_limits_per_user_and_for_all(live: Any, make_app: Callable[..., FastAPI]) -> None:
    app = make_app(
        TERRASCAN_USER_RUNNING_JOBS=50, TERRASCAN_USER_JOBS_PER_DAY=2, TERRASCAN_JOBS_PER_DAY=3
    )
    with TestClient(app) as api:
        for _ in range(2):
            assert api.post(f"{API}/jobs", json=JOB, headers=ALICE).status_code == 202
        assert code(api.post(f"{API}/jobs", json=JOB, headers=ALICE)) == (429, "daily_limit")
        assert api.post(f"{API}/jobs", json=JOB, headers=BOB).status_code == 202
        carol = sign_in("carol")
        assert code(api.post(f"{API}/jobs", json=JOB, headers=carol)) == (429, "daily_limit")
        with live.admin.begin() as db:
            db.execute(text("UPDATE jobs SET created_at = now() - interval '25 hours'"))
        assert api.post(f"{API}/jobs", json=JOB, headers=ALICE).status_code == 202


@pytest.mark.parametrize(
    "change",
    [
        {"geometry": None},
        {"area_id": str(uuid.uuid4())},  # both
        {"sensors": []},
        {"sensors": ["s3"]},
        {"post": {"start": "2025-08-01", "end": "2025-09-19"}},  # before the fire
        {"url": "https://evil.test"},
        {"geometry": {"type": "Point", "coordinates": [-53.2, 47.7]}},
    ],
)
def test_bad_jobs_are_refused(api: TestClient, change: dict[str, Any]) -> None:
    assert api.post(f"{API}/jobs", json=JOB | change, headers=ALICE).status_code == 422


def test_result_only_after_the_job_is_finished(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    for path in ("severity", "layers", "layers/best/tiles/10/1/1"):
        assert code(api.get(f"{API}/jobs/{job}/{path}", headers=ALICE)) == (409, "not_finished")
    finish(live, job)
    result = api.get(f"{API}/jobs/{job}/severity", headers=ALICE).json()
    assert [c["area_km2"] for c in result["classes"]] == [1.5, 3.0, 4.5, 6.0, 7.5]
    assert result["classes"][4]["uncertain_km2"] == 0.25
    assert (result["s1_newest"], result["s2_newest"]) == ("2025-09-18", "2025-09-12")
    assert (result["sev_model_version"], result["pipeline_version"]) == ("sev-1", PIPELINE_VERSION)
    assert result["disclaimer"] == DISCLAIMER
    # The most burned kind of land comes first. Unburned ground does not count for that.
    land = [
        (kind["label"], [(c["severity_class"], c["area_km2"]) for c in kind["classes"]])
        for kind in result["land"]
    ]
    assert land == [("Built-up land", [(2, 3.0)]), ("Forest", [(1, 1.5), (4, 1.0)])]
    assert result["land_is_later"] is False
    with live.admin.begin() as db:
        db.execute(text("UPDATE jobs SET fire_start = '2021-07-01'"))
    older = api.get(f"{API}/jobs/{job}/severity", headers=ALICE).json()
    assert older["land_is_later"] is True  # the map of 2021 can already miss the burned forest


def test_a_failed_job_does_not_show_our_error(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    with live.admin.begin() as db:
        db.execute(text("UPDATE jobs SET status = 'failed', error = 'C:/secret/path'"))
    answer = api.get(f"{API}/jobs/{job}", headers=ALICE)
    assert answer.json()["message"]
    assert "secret" not in answer.text


# Live status


def read_events(response: httpx.Response) -> Iterator[dict[str, Any]]:
    for line in response.iter_lines():
        if line.startswith("data:"):
            yield json.loads(line[5:])


def test_the_stream_sends_changes_until_the_end(
    live: Any, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "POLL_S", 0.05)
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()

    def work() -> None:
        time.sleep(0.3)
        with live.admin.begin() as db:
            db.execute(text("UPDATE jobs SET status = 'running'"))
        time.sleep(0.3)
        finish(live, job["id"])

    thread = Thread(target=work)
    thread.start()
    with api.stream("GET", f"{API}/jobs/{job['id']}/events", headers=ALICE) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        got = [e["status"] for e in read_events(response)]
    thread.join()
    # The job is read before its tiles. When it finishes in between, "running" comes once more,
    # with the new number of tiles.
    assert [status for status, _ in groupby(got)] == ["queued", "running", "succeeded"]
    app: Any = api.app
    assert not app.state.open_streams


def test_the_stream_ends_with_the_token(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "POLL_S", 0.05)
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    start = time.monotonic()
    short = sign_in("alice", seconds=1)
    with api.stream("GET", f"{API}/jobs/{job}/events", headers=short) as response:
        assert [e["status"] for e in read_events(response)] == ["queued"]
    assert time.monotonic() - start < 5


def test_too_many_streams(api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    app: Any = api.app
    with app.state.sessions() as db:
        user = db.scalars(text("SELECT id FROM users WHERE entra_oid = 'alice'")).one()
    app.state.open_streams[user] = events.MAX_STREAMS_PER_USER
    answer = api.get(f"{API}/jobs/{job}/events", headers=ALICE)
    assert code(answer) == (429, "too_many_streams")


# Map layers


def test_layers_and_tiles(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    layers = api.get(f"{API}/jobs/{job}/layers", headers=ALICE).json()
    assert [(layer["name"], len(layer["legend"])) for layer in layers["layers"]] == [
        ("best", 5),
        ("forest", 5),
        ("severity", 4),
        ("radar", 2),
        ("source", 2),
        ("before", 0),
        ("after", 0),
    ]
    assert layers["bounds"] == pytest.approx([-53.2, 47.75, -53.14, 47.79])
    assert layers["disclaimer"] == DISCLAIMER
    url = layers["layers"][0]["tiles"].format(z=10, x=360, y=357)
    tile = api.get(url, headers=ALICE)
    assert (tile.status_code, tile.headers["content-type"]) == (200, "image/png")
    assert tile.headers["cache-control"].startswith("private")
    assert seen(tile) == {(0x9C, 0x1C, 0x2E)}  # the colour of high severity in the legend
    photo = api.get(f"{API}/jobs/{job}/layers/after/tiles/10/360/357", headers=ALICE)
    assert seen(photo) == {(100, 100, 100)}


def seen(tile: httpx.Response) -> set[tuple[int, ...]]:
    """The colours of what is not see-through."""
    with MemoryFile(tile.content) as memory, memory.open() as png:
        *colours, opacity = png.read()
    assert opacity.max() == 255
    return set(zip(*(band[opacity == 255].tolist() for band in colours), strict=True))


def test_nothing_from_the_user_chooses_the_file(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job, radar=False)
    base = f"{API}/jobs/{job}/layers"
    plain = api.get(f"{base}/best/tiles/1/0/0", headers=ALICE)
    odd = api.get(f"{base}/best/tiles/1/0/0?url=https://evil.test/a.tif&path=x", headers=ALICE)
    assert (odd.status_code, odd.content) == (200, plain.content)
    for bad in ("radar/tiles/1/0/0", "other/tiles/1/0/0", "best/tiles/1/2/0", "best/tiles/99/0/0"):
        assert api.get(f"{base}/{bad}", headers=ALICE).status_code in (404, 422)


def test_tiles_without_a_picture(
    live: Any, api: TestClient, files: FolderStorage, caplog: pytest.LogCaptureFixture
) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    base = f"{API}/jobs/{job}/layers"
    assert api.get(f"{base}/best/tiles/3/0/0", headers=ALICE).status_code == 204  # elsewhere
    (files.root / "jobs/x/forest.tif").write_bytes(b"broken")
    for layer in ("severity", "forest"):  # one is missing, and one cannot be read
        answer = api.get(f"{base}/{layer}/tiles/1/0/0", headers=ALICE)
        assert code(answer) == (503, "no_map")
        assert "jobs/" not in answer.text
    assert "map tile failed" in caplog.text
    assert "jobs/x" not in caplog.text


# Explanations


def keep_images(live: Any, tile: str) -> None:
    """The composites and the weights that Grad-CAM needs."""
    with live.admin.begin() as db:
        for start, end in (("2025-06-19", "2025-08-02"), ("2025-08-20", "2025-09-19")):
            db.execute(
                text(
                    "INSERT INTO composites (tile_id, sensor, window_start, window_end, "
                    "pipeline_version, path, mixed_geometry) "
                    "VALUES (:tile, 's2', :start, :end, :version, :path, false)"
                ),
                {
                    "tile": tile,
                    "start": start,
                    "end": end,
                    "version": PIPELINE_VERSION,
                    "path": f"composites/{tile}/s2/{start}_{end}/{PIPELINE_VERSION}/composite.tif",
                },
            )
        db.execute(text("UPDATE model_versions SET weights_sha256 = repeat('c', 64)"))


def test_explain_a_tile(live: Any, api: TestClient, explainer: FakeService) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    url, tile = f"{API}/jobs/{job['id']}/explain", job["tiles"][0]
    body = {"tile_id": tile["tile_id"], "class_id": 4}
    assert code(api.post(url, json=body, headers=ALICE)) == (409, "not_finished")
    finish(live, job["id"])
    assert code(api.post(url, json=body, headers=ALICE)) == (409, "images_not_kept")
    keep_images(live, tile["tile_id"])
    found = api.post(url, json=body, headers=ALICE).json()
    assert found["image"] == "data:image/png;base64," + base64.b64encode(PNG).decode()
    assert (found["label"], found["outline"]) == ("High severity", tile["outline"])
    assert (found["sev_model_version"], found["disclaimer"]) == ("sev-1", DISCLAIMER)
    (asked,) = explainer.asked
    sent = json.loads(asked.content)
    assert sent["after"].startswith(f"composites/{tile['tile_id']}/s2/2025-08-20_2025-09-19/")
    assert (sent["model_version"], sent["weights_sha256"]) == ("sev-1", "c" * 64)
    assert "authorization" not in asked.headers


def test_explanations_that_do_not_work(live: Any, api: TestClient, explainer: FakeService) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    finish(live, job["id"])
    url, tile = f"{API}/jobs/{job['id']}/explain", job["tiles"][0]["tile_id"]
    keep_images(live, tile)

    def ask(**changes: Any) -> httpx.Response:
        return api.post(url, json={"tile_id": tile, "class_id": 4} | changes, headers=ALICE)

    assert code(ask(tile_id="32622-0001-0001")) == (404, "not_found")
    assert code(ask(tile_id="../../etc/passwd")) == (404, "not_found")
    assert ask(class_id=5).status_code == 422  # from radar, there is no severity to explain
    assert explainer.asked == []
    explainer.answer = httpx.Response(204)
    assert code(ask()) == (422, "class_not_there")
    explainer.answer = httpx.Response(500, json={"detail": "/data/models"})
    assert code(ask()) == (503, "no_explain")
    assert "/data" not in ask().text


def test_one_explanation_at_a_time_for_each_user(
    live: Any, api: TestClient, explainer: FakeService
) -> None:
    """The service does one after the other, so one user could keep it from all others."""
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    finish(live, job["id"])
    url, tile = f"{API}/jobs/{job['id']}/explain", job["tiles"][0]["tile_id"]
    keep_images(live, tile)
    body = {"tile_id": tile, "class_id": 4}
    app: Any = api.app
    with app.state.sessions() as db:
        user = db.scalars(text("SELECT id FROM users WHERE entra_oid = 'alice'")).one()
    app.state.explaining.add(user)  # as if one was running
    assert code(api.post(url, json=body, headers=ALICE)) == (429, "one_at_a_time")
    assert explainer.asked == []
    app.state.explaining.clear()
    for status in (500, 200):  # also free again after a failure
        explainer.answer = httpx.Response(
            status, content=PNG, headers={"content-type": "image/png"}
        )
        api.post(url, json=body, headers=ALICE)
        assert app.state.explaining == set()
    assert len(explainer.asked) == 2


# Fires and areas


def test_fires_by_place_and_year(live: Any, api: TestClient) -> None:
    with live.admin.begin() as db:
        for number, (lon, year, size) in enumerate(
            [(-53.2, 2025, 5), (-53.3, 2025, 9), (-120, 2023, 7)]
        ):
            db.execute(
                text(
                    "INSERT INTO fires (source, source_id, year, area_ha, dates_disagree, "
                    "prescribed, ecozone, geom) VALUES "
                    "('nbac', :n, :year, :size, false, false, '', ST_Multi(ST_Buffer(ST_SetSRID("
                    "ST_MakePoint(:lon, 47.8), 4326), 0.02)))"
                ),
                {"n": str(number), "year": year, "size": size, "lon": lon},
            )

    def ids(query: str) -> list[str]:
        answer = api.get(f"{API}/fires{query}", headers=ALICE)
        assert answer.status_code == 200
        return [f["properties"]["source_id"] for f in answer.json()["features"]]

    assert ids("") == ["1", "2", "0"]  # largest first
    assert ids("?bbox=-54,47,-53,48") == ["1", "0"]
    assert ids("?year=2023") == ["2"]
    for bad in ("1,2,3", "a,b,c,d", "-53,47,-54,48", "nan,1,2,3", "-54,47,-53,48);--"):
        assert api.get(f"{API}/fires", params={"bbox": bad}, headers=ALICE).status_code == 422


def add_fire(live: Any, source_id: str, area_ha: float, shape: str) -> int:
    with live.admin.begin() as db:
        found: int = db.scalar(
            text(
                "INSERT INTO fires (source, source_id, year, area_ha, dates_disagree, prescribed, "
                "ecozone, geom) VALUES ('nbac', :source_id, 2025, :area_ha, false, false, '', "
                "ST_SetSRID(ST_GeomFromText(:shape), 4326)) RETURNING id"
            ),
            {"source_id": source_id, "area_ha": area_ha, "shape": shape},
        )
    return found


def coast(points: int) -> str:
    """A ring with teeth of 0.02 degrees, so simplifying to 0.0005 keeps every point."""
    angle = np.linspace(0, 2 * np.pi, points, endpoint=False)
    radius = np.where(np.arange(points) % 2, 0.08, 0.10)
    ring = np.column_stack([-53.2 + radius * np.cos(angle), 47.8 + radius * np.sin(angle)])
    return str(Polygon(ring).wkt)


def test_the_fire_list_has_outlines_for_the_size_of_the_view(live: Any, api: TestClient) -> None:
    add_fire(live, "big", 9000, coast(3000))
    add_fire(live, "small", 1, box(-53.3, 47.6, -53.299, 47.601).wkt)
    add_fire(live, "point", 2, "POINT(-53.1 47.7)")

    def get(bbox: str) -> dict[str, Any]:
        answer = api.get(f"{API}/fires", params={"bbox": bbox}, headers=ALICE)
        assert answer.status_code == 200
        return {f["properties"]["source_id"]: f for f in answer.json()["features"]}

    near, far = get("-53.31,47.59,-53,48"), get("-140,41,-52,70")
    assert len(json.dumps(far["big"])) < len(json.dumps(near["big"])) / 5
    # A fire that is too small for the view is a point, but it does have an outline.
    assert far["small"]["geometry"]["type"] == "Point"
    assert near["small"]["geometry"]["type"] == "Polygon"
    outlines = {name: fire["properties"]["has_outline"] for name, fire in far.items()}
    assert outlines == {"big": True, "small": True, "point": False}


def test_one_fire_has_an_outline_that_a_job_accepts(live: Any, api: TestClient) -> None:
    fire = add_fire(live, "detailed", 20000, coast(12000))
    answer = api.get(f"{API}/fires/{fire}", headers=ALICE)
    assert answer.status_code == 200
    geometry = answer.json()["geometry"]
    body = {"fire_start": "2025-08-03", "geometry": geometry}
    assert api.post(f"{API}/windows/suggest", json=body, headers=ALICE).status_code == 200


def test_a_fire_that_cannot_become_an_area(live: Any, api: TestClient) -> None:
    huge = add_fire(live, "huge", 50001, coast(100))
    point = add_fire(live, "point", 2, "POINT(-53.1 47.7)")
    assert code(api.get(f"{API}/fires/{huge}", headers=ALICE)) == (422, "too_large")
    assert code(api.get(f"{API}/fires/{point}", headers=ALICE)) == (422, "no_outline")
    assert code(api.get(f"{API}/fires/999999", headers=ALICE)) == (404, "not_found")
    assert code(api.get(f"{API}/fires/99999999999999999999", headers=ALICE)) == (404, "not_found")
    assert api.get(f"{API}/fires/{huge}").status_code == 401


def shifted(west: float) -> dict[str, Any]:
    """The usual area, moved to the west."""
    ring = [[x - west, y] for x, y in AREA["coordinates"][0]]
    return {"type": "Polygon", "coordinates": [ring]}


def test_a_list_of_the_users_maps(live: Any, api: TestClient) -> None:
    assert api.get(f"{API}/jobs", headers=ALICE).json()["maps"] == []
    old = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    finish(live, old["id"])
    new = api.post(f"{API}/jobs", json=JOB | {"geometry": shifted(0.3)}, headers=ALICE).json()

    found = api.get(f"{API}/jobs", headers=ALICE).json()
    assert found["disclaimer"] == DISCLAIMER
    assert found["truncated"] is False
    running, ready = found["maps"]
    assert (running["id"], ready["id"]) == (new["id"], old["id"])  # the newest first
    assert (running["status"], running["burned_km2"]) == ("queued", None)
    assert (running["tiles_total"], running["tiles_done"]) == (len(new["tiles"]), 0)
    assert ready["status"] == "succeeded"
    assert ready["burned_km2"] == 1.5 * (2 + 3 + 4 + 5)  # everything but unburned
    assert ready["tiles_done"] == ready["tiles_total"] == len(old["tiles"])
    assert ready["fire_start"] == JOB["fire_start"]
    assert ready["outline"]["type"] in ("Polygon", "MultiPolygon")
    assert "tiles" not in ready


def test_a_map_has_the_name_of_its_fire(live: Any, api: TestClient) -> None:
    """The fire has to be the area of the job, not only touch it."""
    near = box(-53.201, 47.749, -53.139, 47.791).wkt
    fires = {
        "same": add_fire(live, "same", 2000, near),
        "inside": add_fire(live, "inside", 90, box(-53.2, 47.75, -53.19, 47.76).wkt),
        "around": add_fire(live, "around", 90_000, box(-53.5, 47.5, -53.0, 48.0).wkt),
        "other year": add_fire(live, "other year", 2000, box(-53.2, 47.75, -53.14, 47.79).wkt),
    }
    with live.admin.begin() as db:
        db.execute(text("UPDATE fires SET name = 'Kingston' WHERE id = :i"), {"i": fires["same"]})
        db.execute(text("UPDATE fires SET year = 2024 WHERE id = :i"), {"i": fires["other year"]})
    api.post(f"{API}/jobs", json=JOB, headers=ALICE)
    api.post(f"{API}/jobs", json=JOB | {"geometry": shifted(0.08)}, headers=ALICE)

    drawn, known = api.get(f"{API}/jobs", headers=ALICE).json()["maps"]
    assert known["fire"] == {"name": "Kingston", "source_id": "same"}
    assert drawn["fire"] is None


def test_a_recovery_is_not_a_map_of_its_own(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    finish(live, job["id"])
    assert api.post(f"{API}/jobs/{job['id']}/recovery", headers=ALICE).status_code == 202
    assert [m["id"] for m in api.get(f"{API}/jobs", headers=ALICE).json()["maps"]] == [job["id"]]


def test_the_list_of_maps_has_an_end(
    live: Any, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(maps, "MAX_MAPS", 1)
    first = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    assert api.get(f"{API}/jobs", headers=ALICE).json()["truncated"] is False
    last = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    found = api.get(f"{API}/jobs", headers=ALICE).json()
    assert found["truncated"] is True
    assert [m["id"] for m in found["maps"]] == [last["id"]] != [first["id"]]


def test_the_suggestion_can_check_the_users_own_windows(api: TestClient) -> None:
    def ask(**more: Any) -> httpx.Response:
        body = {"fire_start": "2025-08-03", "fire_end": "2025-08-25"} | more
        return api.post(f"{API}/windows/suggest", json=body, headers=ALICE)

    pre, post = JOB["pre"], {"start": "2025-10-01", "end": "2025-10-20"}
    answer = ask(pre=pre, post=post).json()
    assert (answer["pre"], answer["post"]) == (pre, post)
    assert answer["season_mismatch"]
    assert answer["pre_previous_year"] == {"start": "2024-10-01", "end": "2024-10-20"}
    assert code(ask(pre=pre, post={"start": "2025-08-01", "end": "2025-08-20"})) == (
        422,
        "bad_window",
    )
    assert code(ask(pre=pre)) == (422, "invalid_request")  # both or neither


def test_a_slow_query_is_stopped(api: TestClient) -> None:
    with api.app.state.engine.connect() as db:  # type: ignore[attr-defined]
        assert db.scalar(text("SHOW statement_timeout")) == "10s"


def test_saved_areas_can_start_jobs(api: TestClient) -> None:
    saved = api.post(f"{API}/areas", json={"name": " Kingston ", "geometry": AREA}, headers=ALICE)
    assert saved.status_code == 201
    assert [a["name"] for a in api.get(f"{API}/areas", headers=ALICE).json()] == ["Kingston"]
    body = {k: v for k, v in JOB.items() if k != "geometry"} | {"area_id": saved.json()["id"]}
    from_area = api.post(f"{API}/jobs", json=body, headers=ALICE).json()
    drawn = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    assert [t["tile_id"] for t in from_area["tiles"]] == [t["tile_id"] for t in drawn["tiles"]]


# Buildings, roads and recovery


def add_exposure(live: Any, job: str) -> None:
    with live.admin.begin() as db:
        db.execute(
            text(
                "UPDATE results SET exposure = 'available', osm_date = '2026-12-23', "
                "msft_date = '2019-05-08' WHERE job_id = :job"
            ),
            {"job": job},
        )
        for number, (kind, value, source, km) in enumerate(
            [
                ("building", 2, "osm", None),
                ("building", 4, "osm", None),
                ("building", 4, "osm", None),
                ("building", 4, "msft", None),
                ("building", 5, "osm", None),
                ("road", 3, "osm", 1.5),
                ("road", 3, "osm", 0.25),
            ]
        ):
            db.execute(
                text(
                    "INSERT INTO affected_assets (job_id, asset_type, asset_id, class, source, "
                    "length_km, geom) VALUES (:job, :kind, :n, :value, :source, :km, "
                    "ST_SetSRID(ST_MakePoint(-53.1, 47.8), 4326))"
                ),
                {
                    "job": job,
                    "kind": kind,
                    "n": number,
                    "value": value,
                    "source": source,
                    "km": km,
                },
            )


def test_assets_by_class_and_source(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    assert code(api.get(f"{API}/jobs/{job}/assets", headers=ALICE)) == (409, "not_finished")
    finish(live, job)
    add_exposure(live, job)
    found = api.get(f"{API}/jobs/{job}/assets", headers=ALICE).json()
    assert (found["exposure"], found["reason"], found["truncated"]) == ("available", None, False)
    counts = [(b["severity_class"], b["source"], b["count"]) for b in found["buildings"]]
    assert counts == [(4, "msft", 1), (4, "osm", 2), (5, "osm", 1), (2, "osm", 1)]
    words = {b["severity_class"]: b["likelihood"] for b in found["buildings"]}
    assert words == {4: "likely affected", 5: "likely affected", 2: "possibly affected"}
    assert [(r["severity_class"], r["length_km"]) for r in found["roads"]] == [(3, 1.75)]
    assert (found["osm_date"], found["msft_date"]) == ("2026-12-23", "2019-05-08")
    assert found["disclaimer"] == DISCLAIMER
    assert found["pipeline_version"] == PIPELINE_VERSION
    features = found["assets"]["features"]
    assert len(features) == 7
    # Only the shape, the source and the class. Nothing that says whose building it is.
    assert set(features[0]["properties"]) == {
        "asset_type",
        "severity_class",
        "label",
        "likelihood",
        "source",
        "length_km",
    }


def test_no_asset_data_is_not_the_same_as_none_affected(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    for reason in ("outside_region", "no_assets", "failed"):
        with live.admin.begin() as db:
            db.execute(text("UPDATE results SET exposure = :r"), {"r": reason})
        found = api.get(f"{API}/jobs/{job}/assets", headers=ALICE).json()
        assert (found["exposure"], found["reason"]) == ("not_available", reason)


def test_start_recovery_and_read_the_series(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    url = f"{API}/jobs/{job}/recovery"
    assert code(api.post(url, headers=ALICE)) == (409, "not_finished")
    finish(live, job)
    assert code(api.get(url, headers=ALICE)) == (404, "not_found")
    assert code(api.post(url, json={"years": [2025]}, headers=ALICE)) == (422, "bad_years")
    assert code(api.post(url, json={"years": [2999]}, headers=ALICE)) == (422, "bad_years")

    started = api.post(url, json={"years": [2026]}, headers=ALICE)
    assert started.status_code == 202
    new = started.json()
    assert (new["job_type"], new["parent_job_id"], new["pre"]) == ("recovery", job, None)
    assert {t["year"] for t in new["tiles"]} == {2026}
    again = api.post(url, json={"years": [2026]}, headers=ALICE)
    assert (again.status_code, again.json()["id"]) == (200, new["id"])
    assert api.get(url, headers=ALICE).json()["maps"] == []

    waiting = api.get(url, headers=ALICE).json()
    assert (waiting["status"], waiting["years"], waiting["series"]) == ("queued", [2026], [])
    with live.admin.begin() as db:
        db.execute(
            text("UPDATE jobs SET status = 'succeeded', finished_at = now() WHERE id = :j"),
            {"j": new["id"]},
        )
        db.execute(
            text("INSERT INTO recovery VALUES (:j, 2026, 4, 0.5, 0.3, 0.6, 0.9)"), {"j": new["id"]}
        )
    done = api.get(url, headers=ALICE).json()
    assert done["series"] == [
        {
            "year": 2026,
            "severity_class": 4,
            "label": "High severity",
            "ndvi_mean": 0.5,
            "nbr_mean": 0.3,
            "control_nbr_mean": 0.6,
            "recovery_index": 0.5,
            "valid_fraction": 0.9,
        }
    ]
    # A recovery job has no map, and no recovery of its own.
    for path in ("severity", "layers", "assets", "recovery"):
        answer = api.get(f"{API}/jobs/{new['id']}/{path}", headers=ALICE)
        assert code(answer) == (404, "not_found")


def test_recovery_maps_are_drawn_for_the_owner(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    url = f"{API}/jobs/{job}/recovery"
    recovery = api.post(url, json={"years": [2026]}, headers=ALICE).json()["id"]
    with live.admin.begin() as db:
        db.execute(
            text("INSERT INTO recovery_maps VALUES (:j, 2026, 'jobs/r/recovery-2026.tif')"),
            {"j": recovery},
        )
    found = api.get(url, headers=ALICE).json()
    template = f"{API}/jobs/{recovery}/recovery/2026/tiles/{{z}}/{{x}}/{{y}}"
    assert found["maps"] == [{"year": 2026, "tiles": template}]
    assert [entry["value"] for entry in found["legend"]] == [1, 2, 3, 4]

    tile = template.format(z=10, x=360, y=357)
    assert seen(api.get(tile, headers=ALICE)) == {(0x1D, 0x7D, 0x4F)}  # like the forest nearby
    assert api.get(tile, headers=BOB).status_code == 404
    assert api.get(tile.replace("2026", "2025"), headers=ALICE).status_code == 404
    assert api.get(tile.replace("2026", "x"), headers=ALICE).status_code == 422


def test_stopping_a_job(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    url = f"{API}/jobs/{job['id']}/cancel"
    assert code(api.post(url, headers=BOB)) == (404, "not_found")
    with live.worker.begin() as db:
        held = queue.claim_tiles(db, "w", 2)
    stopped = api.post(url, headers=ALICE)
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "cancelled"
    assert stopped.json()["finished_at"] is not None
    assert {t["status"] for t in stopped.json()["tiles"]} == {"waiting"}
    with live.worker.begin() as db:
        assert queue.claim_tiles(db, "w", 100) == []
        assert queue.claim_merge(db) is None
        assert queue.fail_tile(db, held[0], "w", "late") is None
        assert queue.cancelled(db, [uuid.UUID(job["id"])]) == {uuid.UUID(job["id"])}
    # It ends the live view, and makes room for another job.
    with api.stream("GET", f"{API}/jobs/{job['id']}/events", headers=ALICE) as events:
        assert "cancelled" in events.read().decode()
    assert api.post(url, headers=ALICE).json() == stopped.json()


class Bell:
    """Instead of the queue in Azure. Remembers which jobs were stored when it rang."""

    def __init__(self, live: Any, works: bool = True) -> None:
        self._live, self._works = live, works
        self.stored: list[int] = []

    def ring(self) -> bool:
        with self._live.admin.connect() as db:
            self.stored.append(db.scalars(text("SELECT count(*) FROM jobs")).one())
        return self._works


def test_a_new_job_wakes_the_worker(live: Any, api: TestClient) -> None:
    """Only after it is stored, or the worker finds nothing to do and sleeps again."""
    bell = Bell(live)
    api.app.state.wake = bell  # type: ignore[attr-defined]
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE)
    assert job.status_code == 202
    assert bell.stored == [1]
    assert api.post(f"{API}/jobs", json=JOB | {"sensors": []}, headers=ALICE).status_code == 422
    assert bell.stored == [1]
    finish(live, job.json()["id"])
    url = f"{API}/jobs/{job.json()['id']}/recovery"
    assert api.post(url, json={"years": [2026]}, headers=ALICE).status_code == 202
    assert bell.stored == [1, 2]


def test_a_job_that_nobody_would_do_is_stopped(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    api.app.state.wake = Bell(live, works=False)  # type: ignore[attr-defined]
    assert code(api.post(f"{API}/jobs", json=JOB, headers=ALICE)) == (503, "not_started")
    answer = api.post(f"{API}/jobs/{job}/recovery", json={"years": [2026]}, headers=ALICE)
    assert code(answer) == (503, "not_started")
    with live.admin.connect() as db:
        jobs = db.execute(text("SELECT status, finished_at IS NULL FROM jobs ORDER BY created_at"))
        assert [tuple(j) for j in jobs] == [
            ("succeeded", False),
            ("cancelled", False),
            ("cancelled", False),
        ]
        open_tasks = "SELECT count(*) FROM job_tiles WHERE status NOT IN ('done', 'cancelled')"
        assert db.scalars(text(open_tasks)).one() == 0


def test_a_finished_job_cannot_be_stopped(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    before = api.get(f"{API}/jobs/{job}", headers=ALICE).json()
    assert api.post(f"{API}/jobs/{job}/cancel", headers=ALICE).json() == before


def test_recovery_goes_on_where_it_was_stopped(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    url = f"{API}/jobs/{job}/recovery"
    first = api.post(url, json={"years": [2026]}, headers=ALICE).json()
    stats = '{"newest": null, "groups": {}, "nbr": null}'
    done, old = (first["tiles"][n]["tile_id"] for n in (0, 1))
    with live.admin.begin() as db:
        query = text(
            "UPDATE job_tiles SET status = 'done', stats = CAST(:s AS jsonb) "
            "WHERE job_id = :j AND tile_id = :t"
        )
        db.execute(query, {"s": stats, "j": first["id"], "t": done})
        # From before there were maps, so it has to be done again.
        db.execute(query, {"s": '{"newest": null, "groups": {}}', "j": first["id"], "t": old})
    api.post(f"{API}/jobs/{first['id']}/cancel", headers=ALICE)

    second = api.post(url, json={"years": [2026]}, headers=ALICE)
    assert second.status_code == 202
    assert second.json()["id"] != first["id"]
    ready = [t["tile_id"] for t in second.json()["tiles"] if t["status"] == "done"]
    assert ready == [done]


def test_a_recovery_without_maps_can_be_started_again(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, job)
    url = f"{API}/jobs/{job}/recovery"
    old = api.post(url, json={"years": [2026]}, headers=ALICE).json()["id"]
    with live.admin.begin() as db:
        db.execute(
            text(
                "UPDATE job_tiles SET status = 'done', stats = '{\"groups\": {}}' WHERE job_id = :j"
            ),
            {"j": old},
        )
        db.execute(text("UPDATE jobs SET status = 'succeeded' WHERE id = :j"), {"j": old})
    assert api.post(url, json={"years": [2026]}, headers=ALICE).json()["id"] != old


def test_recovery_counts_towards_the_limits(live: Any, make_app: Callable[..., FastAPI]) -> None:
    with TestClient(make_app(TERRASCAN_USER_JOBS_PER_DAY=1)) as api:
        job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
        finish(live, job)
        answer = api.post(f"{API}/jobs/{job}/recovery", headers=ALICE)
        assert code(answer) == (429, "daily_limit")


# Access: every route of spec §12, and nobody else's data


@pytest.fixture
def foreign(live: Any, api: TestClient) -> dict[str, str]:
    """Ids of things that belong to Alice."""
    area = api.post(f"{API}/areas", json={"name": "Mine", "geometry": AREA}, headers=ALICE).json()
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    finish(live, job["id"])
    keep_images(live, job["tiles"][0]["tile_id"])
    with live.admin.begin() as db:
        db.execute(text("INSERT INTO recovery_maps VALUES (:j, 2026, 'x.tif')"), {"j": job["id"]})
    BODIES[f"{API}/jobs/{{job_id}}/explain"]["tile_id"] = job["tiles"][0]["tile_id"]
    return {"job_id": job["id"], "area_id": area["id"]}


# For routes that need a body. Every job has the same tiles.
BODIES: dict[str, dict[str, Any]] = {f"{API}/jobs/{{job_id}}/explain": {"class_id": 4}}
FILL = {"layer": "best", "year": "2026", "z": "1", "x": "0", "y": "0", "fire_id": "1"}
# The same for every signed-in user, so there is no owner to check. Never add a user's data.
SHARED = {f"{API}/fires/{{fire_id}}"}


def owned_routes(app: FastAPI) -> list[tuple[str, str]]:
    """Every route with an id of something that a user owns."""
    return [
        (method, path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if re.search(r"\{\w*_id\}", path) and path not in SHARED
    ]


def test_every_owned_route_hides_what_belongs_to_others(
    api: TestClient, foreign: dict[str, str]
) -> None:
    """New routes with an id are tested without a change here. An unknown id name fails."""
    app: Any = api.app
    routes = owned_routes(app)
    assert len(routes) >= 8
    for method, path in routes:
        real = path.format(**foreign, **FILL)
        missing = path.format(**dict.fromkeys(foreign, str(uuid.uuid4())), **FILL)
        body = BODIES.get(path)
        with api.stream(method, real, headers=ALICE, json=body) as mine:
            assert mine.status_code < 300, f"{method} {path} does not work for the owner"
        theirs = api.request(method, real, headers=BOB, json=body)
        nothing = api.request(method, missing, headers=BOB, json=body)
        assert theirs.status_code == 404, f"{method} {path} shows data of another user"
        assert theirs.json() == nothing.json(), f"{method} {path} shows that the id exists"


def test_ids_in_a_body_and_lists_are_owner_only(api: TestClient, foreign: dict[str, str]) -> None:
    body = {k: v for k, v in JOB.items() if k != "geometry"} | {"area_id": foreign["area_id"]}
    assert code(api.post(f"{API}/jobs", json=body, headers=BOB)) == (404, "not_found")
    assert api.get(f"{API}/areas", headers=BOB).json() == []
    assert api.get(f"{API}/jobs", headers=BOB).json()["maps"] == []
    assert len(api.get(f"{API}/jobs", headers=ALICE).json()["maps"]) == 1


def test_every_route_but_health_needs_a_token(api: TestClient, foreign: dict[str, str]) -> None:
    app: Any = api.app
    public = set()
    for path, item in app.openapi()["paths"].items():
        for method in item:
            url = path.format(**foreign, **FILL)
            for headers in ({}, {"Authorization": "Bearer nonsense"}):
                if api.request(method, url, headers=headers).status_code != 401:
                    public.add(path)
            assert api.request(method, f"{url}?access_token=x").status_code == 401 or path in public
    assert public == {f"{API}/health", f"{API}/ready"}


def test_a_token_of_an_hour_ago_does_not_work(api: TestClient) -> None:
    old = sign_in("alice", seconds=-timedelta(hours=1).total_seconds())
    assert api.get(f"{API}/areas", headers=old).status_code == 401


# Deleting an account (ADR 0043)


def left_over(live: Any) -> dict[str, int]:
    """Rows of every table with something of a user."""
    tables = (
        "users, user_details, areas, jobs, job_tiles, results, severity_stats, land_stats, "
        "recovery_maps"
    )
    with live.admin.connect() as db:
        return {
            name: db.scalars(select(func.count()).select_from(table(name))).one()
            for name in tables.split(", ")
        }


def test_deleting_an_account_leaves_nothing(live: Any, api: TestClient) -> None:
    api.post(f"{API}/areas", json={"name": "Mine", "geometry": AREA}, headers=ALICE)
    api.post(f"{API}/profile", json=NO_DETAILS | {"phone": "709 555 0100"}, headers=ALICE)
    done = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    finish(live, done)
    recovery = api.post(
        f"{API}/jobs/{done}/recovery", json={"years": [2026]}, headers=ALICE
    ).json()["id"]
    running = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()["id"]
    with live.worker.begin() as db:
        assert queue.claim_tiles(db, "w", 1)
    bell = Bell(live)
    api.app.state.wake = bell  # type: ignore[attr-defined]

    assert api.post(f"{API}/account/delete", headers=ALICE).status_code == 204
    assert set(left_over(live).values()) == {0}
    assert bell.stored == [0]  # the worker is called after it, to remove the files
    with live.admin.connect() as db:
        waiting = db.execute(text("SELECT job_id::text, files_removed FROM removed_jobs"))
        assert {tuple(row) for row in waiting} == {
            (done, False),
            (recovery, False),
            (running, False),
        }
    # The sign-in still works, with an empty account.
    assert api.get(f"{API}/jobs", headers=ALICE).json()["maps"] == []
    assert api.get(f"{API}/profile", headers=ALICE).json()["phone"] is None


def test_deleting_an_account_changes_nothing_of_others(live: Any, api: TestClient) -> None:
    job = api.post(f"{API}/jobs", json=JOB, headers=ALICE).json()
    finish(live, job["id"])
    api.post(f"{API}/profile", json=NO_DETAILS | {"phone": "709 555 0100"}, headers=ALICE)
    before = left_over(live)
    assert api.post(f"{API}/account/delete", headers=BOB).status_code == 204
    assert left_over(live) == before
    assert api.get(f"{API}/jobs/{job['id']}", headers=ALICE).json()["status"] == "succeeded"
    with live.admin.connect() as db:
        assert db.scalars(text("SELECT count(*) FROM removed_jobs")).one() == 0


def test_an_account_can_be_deleted_twice(api: TestClient) -> None:
    for _ in range(2):
        assert api.post(f"{API}/account/delete", headers=ALICE).status_code == 204


def test_an_account_is_deleted_when_nobody_can_be_woken(live: Any, api: TestClient) -> None:
    """The files go later, when something else wakes the worker."""
    api.post(f"{API}/jobs", json=JOB, headers=ALICE)
    api.app.state.wake = Bell(live, works=False)  # type: ignore[attr-defined]
    assert api.post(f"{API}/account/delete", headers=ALICE).status_code == 204
    assert left_over(live)["jobs"] == 0


def test_deleting_an_account_does_not_reset_the_limit_for_all(
    make_app: Callable[..., FastAPI],
) -> None:
    with TestClient(make_app(TERRASCAN_JOBS_PER_DAY=1)) as api:
        assert api.post(f"{API}/jobs", json=JOB, headers=ALICE).status_code == 202
        api.post(f"{API}/account/delete", headers=ALICE)
        assert code(api.post(f"{API}/jobs", json=JOB, headers=ALICE)) == (429, "daily_limit")


# The profile (ADR 0037)

JPEG = b"\xff\xd8\xff\xe0 a small picture \xff\xd9"
NO_DETAILS = {"birthday": None, "phone": None, "city": None, "state": None, "country": None}
EMPTY = NO_DETAILS | {"picture": None}
DETAILS = {
    "birthday": "1990-08-03",
    "phone": "+1 (709) 555-0100",
    "city": "St. John's",
    "state": "Terre-Neuve-et-Labrador",
    "country": "Côte d'Ivoire",
}


def as_text(jpeg: bytes) -> str:
    return base64.b64encode(jpeg).decode()


def test_a_profile_is_empty_until_the_user_adds_something(api: TestClient) -> None:
    assert api.get(f"{API}/profile", headers=ALICE).json() == EMPTY
    saved = api.post(f"{API}/profile", json=DETAILS, headers=ALICE)
    assert (saved.status_code, saved.json()) == (200, EMPTY | DETAILS)
    picture = api.post(f"{API}/profile/picture", json={"jpeg": as_text(JPEG)}, headers=ALICE)
    everything = DETAILS | {"picture": f"data:image/jpeg;base64,{as_text(JPEG)}"}
    assert picture.json() == everything
    answer = api.get(f"{API}/profile", headers=ALICE)
    assert answer.json() == everything
    assert answer.headers["cache-control"] == "no-store"


def test_everything_in_a_profile_can_be_removed(live: Any, api: TestClient) -> None:
    api.post(f"{API}/profile", json=DETAILS, headers=ALICE)
    api.post(f"{API}/profile/picture", json={"jpeg": as_text(JPEG)}, headers=ALICE)
    api.post(f"{API}/profile", json=NO_DETAILS, headers=ALICE)
    assert api.post(f"{API}/profile/picture", json={"jpeg": None}, headers=ALICE).json() == EMPTY
    with live.admin.begin() as db:
        kept = db.execute(text("SELECT * FROM user_details")).one()._asdict()
    assert {name for name, value in kept.items() if value is not None} == {"user_id"}


def test_nobody_else_sees_or_changes_a_profile(api: TestClient) -> None:
    api.post(f"{API}/profile", json=DETAILS, headers=ALICE)
    api.post(f"{API}/profile/picture", json={"jpeg": as_text(JPEG)}, headers=ALICE)
    assert api.get(f"{API}/profile", headers=BOB).json() == EMPTY
    api.post(f"{API}/profile", json=NO_DETAILS | {"phone": "12345"}, headers=BOB)
    api.post(f"{API}/profile/picture", json={"jpeg": None}, headers=BOB)
    hers = api.get(f"{API}/profile", headers=ALICE).json()
    assert (hers["phone"], hers["city"]) == (DETAILS["phone"], DETAILS["city"])
    assert hers["picture"] is not None
    for method, path in (("GET", ""), ("POST", ""), ("POST", "/picture")):
        assert code(api.request(method, f"{API}/profile{path}")) == (401, "unauthorised")


@pytest.mark.parametrize(
    "wrong",
    [
        {"birthday": "1899-12-31"},
        {"birthday": "2999-01-01"},
        {"birthday": "tomorrow"},
        {"phone": "call me"},
        {"phone": "+ () ()"},
        {"phone": "1" * 26},
        {"phone": "<b>12345</b>"},
        {"city": "x" * 129},
        {"state": "New\x00foundland"},
        {"country": "Can\nada"},
        {"user_id": "somebody"},
    ],
)
def test_a_profile_takes_only_what_makes_sense(api: TestClient, wrong: dict[str, str]) -> None:
    answer = api.post(f"{API}/profile", json=DETAILS | wrong, headers=ALICE)
    assert code(answer) == (422, "invalid_request")
    assert not any(value in answer.text for value in wrong.values())  # never sent back
    assert api.get(f"{API}/profile", headers=ALICE).json() == EMPTY


@pytest.mark.parametrize(
    ("jpeg", "expected"),
    [
        (as_text(b"<svg onload=alert(1)>"), (422, "not_a_picture")),
        (as_text(PNG), (422, "not_a_picture")),
        (as_text(b"\xff\xd8\xff" + b"0" * 100_000 + b"\xff\xd9"), (413, "picture_too_large")),
        ("not base64!", (422, "invalid_request")),
    ],
)
def test_a_picture_is_a_small_jpeg(api: TestClient, jpeg: str, expected: tuple[int, str]) -> None:
    answer = api.post(f"{API}/profile/picture", json={"jpeg": jpeg}, headers=ALICE)
    assert code(answer) == expected
