"""Deploy one commit to Azure (ADR 0042). Only GitHub runs this, see .github/workflows/deploy.yml.

It uses nothing but the standard library: this job may change our apps in Azure, so it does not
install packages. The logs of the job are public, so they never contain an answer of Azure.
"""

import argparse
import json
import os
import re
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import Message
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

APPS = {  # and which of our two images each one runs. The API is last, because we check it.
    "terrascan-explain": "explain",
    "terrascan-worker": "app",
    "terrascan-api": "app",
}
WEBSITE = "terrascan-web"
MIGRATIONS = "terrascan/db/migrations/versions"
# What a visitor without an account has to get.
EXPECTED = {"ready": 200, "fires": 401, "docs": 404, "openapi.json": 404}
HEADERS = (
    "content-security-policy",
    "strict-transport-security",
    "x-content-type-options",
    "x-frame-options",
)
AZURE = "https://management.azure.com"
APPS_API, SITES_API = "2025-01-01", "2024-04-01"
AUDIENCE = "api://AzureADTokenExchange"
# Microsoft's upload tool, pinned by digest. Dependabot does not see this line.
UPLOADER = (
    "mcr.microsoft.com/appsvc/staticappsclient"
    "@sha256:c54976d8ae2afd77b24cb0bef15e7a24fc01ccc0b6ee2e2cfa0691e4a24518fd"
)
TRIES = 40
WAIT_S = 6.0
TIMEOUT_S = 60.0  # an API that sleeps needs about 30 seconds


class DeployError(RuntimeError):
    """Something the log may show."""


@dataclass(frozen=True)
class Answer:
    status: int
    headers: Mapping[str, str]  # lower case names
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body)


Send = Callable[[str, str, dict[str, str] | None, bytes | None], Answer]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


def send(
    method: str, url: str, headers: dict[str, str] | None = None, body: bytes | None = None
) -> Answer:
    if not url.startswith("https://"):
        raise DeployError("only https")
    request = Request(url, data=body, headers=headers or {}, method=method)  # noqa: S310
    try:
        with build_opener(_NoRedirect).open(request, timeout=TIMEOUT_S) as found:
            return Answer(found.status, _lower(found.headers), found.read())
    except HTTPError as error:
        return Answer(error.code, _lower(error.headers), error.read())


def _lower(headers: Message) -> dict[str, str]:
    return {name.lower(): value for name, value in headers.items()}


def hide(secret: str) -> str:
    """GitHub replaces it with *** in everything that is logged from now on."""
    print(f"::add-mask::{secret}", flush=True)
    return secret


def azure_token(env: Mapping[str, str], send: Send = send, service: str = AZURE) -> str:
    """GitHub says who we are, and Azure accepts that. There is no password (spec §15.6)."""
    url = f"{env['ACTIONS_ID_TOKEN_REQUEST_URL']}&audience={quote(AUDIENCE, safe='')}"
    bearer = {"Authorization": f"Bearer {env['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}"}
    answer = send("GET", url, bearer, None)
    if answer.status != 200:
        raise DeployError(f"GitHub gave no token: {answer.status}")
    form = {
        "grant_type": "client_credentials",
        "client_id": env["AZURE_CLIENT_ID"],
        "client_assertion": hide(answer.json()["value"]),
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
        "scope": f"{service}/.default",
    }
    login = f"https://login.microsoftonline.com/{env['AZURE_TENANT_ID']}/oauth2/v2.0/token"
    answer = send("POST", login, None, urlencode(form).encode())
    if answer.status != 200:
        number = re.search(rb"AADSTS\d+", answer.body)
        raise DeployError(f"Azure refused the login: {number[0].decode() if number else '?'}")
    return hide(answer.json()["access_token"])


class Cloud:
    """The resource group of TerraScan."""

    def __init__(self, group: str, token: str, send: Send = send) -> None:
        self._group = group
        self._token = token
        self.send = send

    def ask(self, method: str, path: str, version: str, content: Any = None) -> Any:
        url = f"{AZURE}{self._group}/providers{path}?api-version={version}"
        headers = {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}
        body = None if content is None else json.dumps(content).encode()
        answer = self.send(method, url, headers, body)
        if answer.status >= 300:
            code = re.search(rb'"code"\s*:\s*"(\w+)"', answer.body)
            raise DeployError(f"Azure: {answer.status} {code[1].decode() if code else ''}")
        return answer.json() if answer.body else None

    def app(self, name: str) -> Any:
        return self.ask("GET", f"/Microsoft.App/containerApps/{name}", APPS_API)

    def switch(self, name: str, image: str, commit: str) -> None:
        """Another image, and nothing else. Returns when a copy with it has started."""
        app = self.app(name)
        state = app["properties"]
        before, template = state["latestRevisionName"], state["template"]
        same = template["containers"][0]["image"] == image
        template["containers"][0]["image"] = image
        template.pop("revisionSuffix", None)
        change = {
            "tags": (app.get("tags") or {}) | {"commit": commit},
            "properties": {"template": template},
        }
        self.ask("PATCH", f"/Microsoft.App/containerApps/{name}", APPS_API, change)
        for _ in range(TRIES):
            state = self.app(name)["properties"]
            newest = state["latestRevisionName"]
            if (
                state["provisioningState"] == "Succeeded"
                and state["template"]["containers"][0]["image"] == image
                and (same or newest != before)
                and state.get("latestReadyRevisionName") == newest
            ):
                return
            time.sleep(WAIT_S)
        raise DeployError(f"{name} did not start with the new image")


def find_image(send: Send, repository: str, kind: str, commit: str) -> str:
    """The image of a commit, by its digest, which nobody can point elsewhere (ADR 0040)."""
    name = f"{repository.lower()}-{kind}"
    token = send("GET", f"https://ghcr.io/token?scope=repository:{name}:pull", None, None)
    headers = {
        "Authorization": f"Bearer {token.json()['token']}",
        "Accept": "application/vnd.oci.image.index.v1+json, "
        "application/vnd.oci.image.manifest.v1+json, "
        "application/vnd.docker.distribution.manifest.list.v2+json, "
        "application/vnd.docker.distribution.manifest.v2+json",
    }
    answer = send("HEAD", f"https://ghcr.io/v2/{name}/manifests/{commit}", headers, None)
    if answer.status != 200:
        raise DeployError(f"there is no image {kind} of this commit")
    return f"ghcr.io/{name}@{answer.headers['docker-content-digest']}"


def is_commit(text: str) -> bool:
    return re.fullmatch(r"[0-9a-f]{40}", text) is not None


def new_migrations(old: str, new: str) -> list[str]:
    """Changes of the database between two commits, in both directions."""
    command = ["git", "diff", "--name-only", old, new, "--", MIGRATIONS]
    found = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603
    return found.stdout.split()


def check_api(send: Send, host: str) -> None:
    for page, expected in EXPECTED.items():
        status = 0
        for _ in range(TRIES):
            try:
                status = send("GET", f"https://{host}/api/v1/{page}", None, None).status
            except (OSError, HTTPException):  # it sleeps, or starts
                status = 0
            if status == expected:
                break
            time.sleep(WAIT_S)
        print(f"API /{page}: {status}", flush=True)
        if status != expected:
            raise DeployError(f"the API answers {status} for /{page}, and not {expected}")


def deploy(cloud: Cloud, repository: str, commit: str, database_ready: bool) -> None:
    """Give all apps the images of a commit. If something is wrong, put the old ones back."""
    if not is_commit(commit):
        raise DeployError("this is not a whole commit")
    images = {kind: find_image(cloud.send, repository, kind, commit) for kind in ("app", "explain")}
    old: dict[str, tuple[str, str]] = {}
    for name in APPS:
        app = cloud.app(name)
        image = app["properties"]["template"]["containers"][0]["image"]
        old[name] = image, (app.get("tags") or {}).get("commit") or image.rpartition(":")[2]
    running = old["terrascan-api"][1]
    if not is_commit(running):
        raise DeployError("it is not known which commit runs now")
    changed = new_migrations(running, commit)
    if changed and not database_ready:
        raise DeployError(
            f"the database has to change first: {', '.join(changed)}. "
            "Do that by hand, then start this workflow by hand (docs/cloud.md)."
        )
    try:
        for name, kind in APPS.items():
            cloud.switch(name, images[kind], commit)
            print(f"{name} runs {commit[:7]}", flush=True)
        check_api(
            cloud.send, cloud.app("terrascan-api")["properties"]["configuration"]["ingress"]["fqdn"]
        )
    except (DeployError, OSError, HTTPException) as error:
        print(f"::error::{error if isinstance(error, DeployError) else type(error).__name__}")
        for name, (image, was) in old.items():
            cloud.switch(name, image, was)
        raise DeployError("the new images did not work, and the old images are back") from None


def upload_website(cloud: Cloud, folder: Path, api_url: str) -> None:
    for file in ("index.html", "staticwebapp.config.json"):
        if not (folder / file).is_file():
            raise DeployError(f"the website has no {file}")
    site = f"/Microsoft.Web/staticSites/{WEBSITE}"
    # The token can replace the website. It is asked for each time and never stored.
    secrets = cloud.ask("POST", f"{site}/listSecrets", SITES_API)
    token = hide(secrets["properties"]["apiKey"])
    settings = {
        "DEPLOYMENT_ACTION": "upload",
        "DEPLOYMENT_PROVIDER": "SwaCli",
        "REPOSITORY_BASE": "/site",
        "APP_LOCATION": "/site",
        "CONFIG_FILE_LOCATION": "/site",
        "SKIP_APP_BUILD": "true",
        "SKIP_API_BUILD": "true",
    }
    command = ["docker", "run", "--rm", "--cap-drop", "ALL"]
    command += ["--security-opt", "no-new-privileges:true"]
    command += ["--volume", f"{folder.resolve()}:/site:ro"]
    for name, value in settings.items():
        command += ["--env", f"{name}={value}"]
    command += ["--env", "DEPLOYMENT_TOKEN"]  # only the name: docker takes the value from env
    command += ["--entrypoint", "/bin/staticsites/StaticSitesClient", UPLOADER]
    subprocess.run(command, env={**os.environ, "DEPLOYMENT_TOKEN": token}, check=True)  # noqa: S603
    host = cloud.ask("GET", site, SITES_API)["properties"]["defaultHostname"]
    check_website(cloud.send, host, (folder / "index.html").read_bytes(), api_url)


def check_website(send: Send, host: str, page: bytes, api_url: str) -> None:
    """The new page is there, with the security headers of spec §15.3."""
    for _ in range(TRIES):
        answer = send("GET", f"https://{host}/", None, None)
        if answer.status == 200 and answer.body == page:
            break
        time.sleep(WAIT_S)
    else:
        raise DeployError("the website does not show the new version")
    missing = [name for name in HEADERS if name not in answer.headers]
    if missing:
        raise DeployError(f"the website has no {', '.join(missing)}")
    if f"https://{urlsplit(api_url).netloc}" not in answer.headers["content-security-policy"]:
        raise DeployError("the website is not allowed to use the API")
    print("the website shows the new version", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    apps = commands.add_parser("apps")
    apps.add_argument("commit")
    apps.add_argument("--database-ready", action="store_true")
    website = commands.add_parser("website")
    website.add_argument("folder", type=Path)
    asked = parser.parse_args()
    env = os.environ
    group = f"/subscriptions/{env['AZURE_SUBSCRIPTION_ID']}/resourceGroups/{env['AZURE_GROUP']}"
    try:
        cloud = Cloud(group, azure_token(env))
        if asked.command == "apps":
            deploy(cloud, env["GITHUB_REPOSITORY"], asked.commit, asked.database_ready)
        else:
            upload_website(cloud, asked.folder, env["VITE_API_URL"])
    except DeployError as error:
        raise SystemExit(f"::error::{error}") from None


if __name__ == "__main__":
    main()
