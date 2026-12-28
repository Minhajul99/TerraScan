"""Deploying from GitHub, with Azure and the registry in memory (ADR 0042)."""

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from terrascan import deploy
from terrascan.deploy import Answer, Cloud, DeployError

OLD, NEW = "a" * 40, "b" * 40
GROUP = "/subscriptions/s/resourceGroups/g"
API = "terrascan-api.example.test"


class World:
    """Azure, GHCR and the API of TerraScan."""

    def __init__(self) -> None:
        self.apps = {name: self._app(name) for name in deploy.APPS}
        self.refused: set[str] = set()  # images that never become ready
        self.api = {"ready": 200, "fires": 401, "docs": 404, "openapi.json": 404}
        self.after: dict[str, int] = {}  # what the API answers with the new image
        self.asleep = 0
        self.history: list[tuple[str, str]] = []

    @staticmethod
    def _app(name: str) -> dict[str, Any]:
        return {
            "tags": {"owner": "x"},
            "properties": {
                "provisioningState": "Succeeded",
                "latestRevisionName": "r1",
                "latestReadyRevisionName": "r1",
                "configuration": {"ingress": {"fqdn": API}},
                "template": {
                    "containers": [
                        {"image": f"ghcr.io/o/t-{deploy.APPS[name]}:{OLD}", "env": [{"name": "A"}]}
                    ],
                    "scale": {"rules": [{"name": "wake", "custom": {"identity": "me"}}]},
                },
            },
        }

    def image(self, name: str) -> str:
        return str(self.apps[name]["properties"]["template"]["containers"][0]["image"])

    def __call__(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
    ) -> Answer:
        parts = urlsplit(url)
        if parts.hostname == "ghcr.io":
            if parts.path == "/token":
                return Answer(200, {}, b'{"token": "anonymous"}')
            found = parts.path.endswith((OLD, NEW))
            kind = "app" if "-app/" in parts.path else "explain"
            digest = {"docker-content-digest": f"sha256:{kind}-{parts.path[-1]}"}
            return Answer(200, digest, b"") if found else Answer(404, {}, b"")
        if parts.hostname == API:
            if self.asleep:
                self.asleep -= 1
                raise TimeoutError
            new = self.image("terrascan-api").endswith("app-b")
            answers = self.api | (self.after if new else {})
            return Answer(answers[parts.path.removeprefix("/api/v1/")], {}, b"")
        assert parts.hostname == "management.azure.com"
        assert (headers or {})["Authorization"] == "Bearer azure"
        name = parts.path.rpartition("/")[2]
        app = self.apps[name]
        if method == "PATCH":
            change = json.loads(body or b"")
            image = change["properties"]["template"]["containers"][0]["image"]
            self.history.append((name, image))
            state = app["properties"]
            state["template"] = change["properties"]["template"]
            app["tags"] = change["tags"]
            state["latestRevisionName"] += "+"
            if image not in self.refused:
                state["latestReadyRevisionName"] = state["latestRevisionName"]
            return Answer(202, {}, b"")
        return Answer(200, {}, json.dumps(app).encode())


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.setattr(deploy.time, "sleep", lambda _: None)
    monkeypatch.setattr(deploy, "TRIES", 3)
    monkeypatch.setattr(deploy, "new_migrations", lambda old, new: [])
    return World()


@pytest.fixture
def run(world: World) -> Callable[..., None]:
    def deploy_it(commit: str = NEW, database_ready: bool = False) -> None:
        deploy.deploy(Cloud(GROUP, "azure", world), "o/t", commit, database_ready)

    return deploy_it


def test_all_apps_get_the_images_of_the_commit(world: World, run: Callable[..., None]) -> None:
    before = copy.deepcopy(world.apps)
    run()
    assert world.image("terrascan-api") == "ghcr.io/o/t-app@sha256:app-b"
    assert world.image("terrascan-worker") == "ghcr.io/o/t-app@sha256:app-b"
    assert world.image("terrascan-explain") == "ghcr.io/o/t-explain@sha256:explain-b"
    for name, app in world.apps.items():
        assert app["tags"] == {"owner": "x", "commit": NEW}
        old, new = before[name]["properties"]["template"], app["properties"]["template"]
        assert new["scale"] == old["scale"]  # the rule that wakes the worker, with its identity
        assert new["containers"][0]["env"] == old["containers"][0]["env"]


def test_an_api_that_sleeps_gets_time(world: World, run: Callable[..., None]) -> None:
    world.asleep = 2
    run()
    assert world.apps["terrascan-api"]["tags"]["commit"] == NEW


@pytest.mark.parametrize(
    "answers", [{"ready": 503}, {"fires": 200}, {"docs": 200}, {"openapi.json": 200}]
)
def test_a_bad_api_goes_back(
    world: World, run: Callable[..., None], answers: dict[str, int]
) -> None:
    before = {name: world.image(name) for name in deploy.APPS}
    world.after = answers
    with pytest.raises(DeployError, match="old images are back"):
        run()
    assert {name: world.image(name) for name in deploy.APPS} == before
    assert all(app["tags"] == {"owner": "x", "commit": OLD} for app in world.apps.values())


def test_an_app_that_does_not_start_goes_back(world: World, run: Callable[..., None]) -> None:
    before = {name: world.image(name) for name in deploy.APPS}
    world.refused = {"ghcr.io/o/t-app@sha256:app-b"}
    with pytest.raises(DeployError, match="old images are back"):
        run()
    assert {name: world.image(name) for name in deploy.APPS} == before


def test_a_change_of_the_database_needs_a_person(
    world: World, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    def changed(old: str, new: str) -> list[str]:
        asked.append((old, new))
        return ["0009_x.py"]

    monkeypatch.setattr(deploy, "new_migrations", changed)
    with pytest.raises(DeployError, match=r"0009_x\.py"):
        run()
    assert world.history == []
    assert asked == [(OLD, NEW)]
    run(database_ready=True)
    assert world.apps["terrascan-api"]["tags"]["commit"] == NEW


def test_the_commit_that_runs_is_known_from_the_tag(
    world: World, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    run()
    asked = []
    monkeypatch.setattr(deploy, "new_migrations", lambda old, new: asked.append((old, new)))
    run(OLD)
    assert asked == [(NEW, OLD)]


@pytest.mark.parametrize("commit", ["main", "b" * 39, f"{NEW}\n", "--output=x"])
def test_only_a_whole_commit(world: World, run: Callable[..., None], commit: str) -> None:
    with pytest.raises(DeployError, match="commit"):
        run(commit)
    assert world.history == []


def test_a_commit_without_images_changes_nothing(world: World, run: Callable[..., None]) -> None:
    with pytest.raises(DeployError, match="no image"):
        run("c" * 40)
    assert world.history == []


def test_the_login_has_no_secret(capsys: pytest.CaptureFixture[str]) -> None:
    asked = []

    def send(
        method: str, url: str, headers: dict[str, str] | None = None, body: bytes | None = None
    ) -> Answer:
        asked.append((url, headers, body))
        if "github.test" in url:
            return Answer(200, {}, b'{"value": "from-github"}')
        return Answer(200, {}, b'{"access_token": "from-azure"}')

    env = {
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://github.test/token?v=1",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "request",
        "AZURE_TENANT_ID": "tenant",
        "AZURE_CLIENT_ID": "client",
    }
    assert deploy.azure_token(env, send) == "from-azure"
    assert asked[0][0] == "https://github.test/token?v=1&audience=api%3A%2F%2FAzureADTokenExchange"
    assert asked[1][0] == "https://login.microsoftonline.com/tenant/oauth2/v2.0/token"
    form = parse_qs(asked[1][2].decode())
    assert form["client_assertion"] == ["from-github"]
    assert "client_secret" not in form
    lines = capsys.readouterr().out.splitlines()
    assert lines == ["::add-mask::from-github", "::add-mask::from-azure"]


def test_errors_do_not_show_what_azure_answered() -> None:
    def send(*_: Any) -> Answer:
        return Answer(403, {}, b'{"error": {"code": "Denied", "message": "id 1234"}}')

    with pytest.raises(DeployError, match="403 Denied") as error:
        Cloud(GROUP, "azure", send).ask("GET", "/x", "2025-01-01")
    assert "1234" not in str(error.value)


HEADERS = {
    "content-security-policy": f"default-src 'none'; connect-src 'self' https://{API}",
    "strict-transport-security": "max-age=1",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
}


def test_the_website_is_uploaded_and_checked(
    world: World,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "index.html").write_bytes(b"new page")
    (tmp_path / "staticwebapp.config.json").write_text("{}")
    page, headers = [b"old page", b"new page"], dict(HEADERS)
    ran: list[tuple[list[str], dict[str, str]]] = []

    def send(
        method: str, url: str, _: dict[str, str] | None = None, body: bytes | None = None
    ) -> Answer:
        if url == "https://site.test/":
            return Answer(200, headers, page.pop(0) if len(page) > 1 else page[0])
        if "listSecrets" in url:
            assert method == "POST"
            return Answer(200, {}, b'{"properties": {"apiKey": "upload-token"}}')
        return Answer(200, {}, b'{"properties": {"defaultHostname": "site.test"}}')

    def docker(command: list[str], env: dict[str, str], check: bool) -> None:
        assert check
        ran.append((command, env))

    monkeypatch.setattr(deploy.subprocess, "run", docker)
    cloud = Cloud(GROUP, "azure", send)
    deploy.upload_website(cloud, tmp_path, f"https://{API}/api/v1")
    command, env = ran[0]
    assert env["DEPLOYMENT_TOKEN"] == "upload-token"  # noqa: S105
    assert "upload-token" not in " ".join(command)
    assert capsys.readouterr().out.splitlines()[0] == "::add-mask::upload-token"

    del headers["x-frame-options"]
    with pytest.raises(DeployError, match="x-frame-options"):
        deploy.upload_website(cloud, tmp_path, f"https://{API}/api/v1")


def test_a_website_without_its_security_settings_is_not_uploaded(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_bytes(b"x")

    def never(*_: Any) -> Answer:
        raise AssertionError

    with pytest.raises(DeployError, match="staticwebapp"):
        deploy.upload_website(Cloud(GROUP, "azure", never), tmp_path, "https://a.test/api/v1")
