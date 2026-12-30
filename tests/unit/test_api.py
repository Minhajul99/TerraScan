"""The API without a database: health, error shape, OpenAPI and settings (spec §12, §15)."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import QueryCanceled
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from terrascan.api.errors import ApiError
from terrascan.api.main import create_app
from terrascan.api.settings import ApiSettings

# Nothing listens on port 1. The password must never show up in a response.
NO_DATABASE = "postgresql://api:hunter2@127.0.0.1:1/terrascan"


def settings(env: str = "local") -> ApiSettings:
    values: dict[str, object] = {"ENV": env, "TERRASCAN_API_DATABASE_URL": NO_DATABASE}
    if env == "local":
        return ApiSettings.model_validate(values | {"AUTH_DISABLED": True})
    return ApiSettings.model_validate(
        values
        | {
            "TERRASCAN_AUTH_ISSUER": "https://issuer.test",
            "TERRASCAN_AUTH_AUDIENCE": "terrascan-api",
            "TERRASCAN_AUTH_JWKS_URL": "https://issuer.test/keys",
        }
    )


@pytest.fixture
def app() -> FastAPI:
    return create_app(settings())


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_health_does_not_need_the_database(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_not_ready_without_a_database(client: TestClient) -> None:
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json() == {
        "error": {"code": "not_ready", "message": "The database is not available.", "details": {}}
    }


def test_unknown_path_has_the_error_shape(client: TestClient) -> None:
    response = client.get("/api/v1/nothing")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Not Found", "details": {}}
    }


def test_wrong_method_keeps_its_headers(client: TestClient) -> None:
    response = client.post("/api/v1/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert response.headers["allow"] == "GET"


def test_api_error_carries_its_code_and_details(app: FastAPI, client: TestClient) -> None:
    @app.get("/fail")
    def fail() -> None:
        raise ApiError(422, "too_large", "The area is too large.", {"max_km2": 500})

    response = client.get("/fail")
    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "too_large",
            "message": "The area is too large.",
            "details": {"max_km2": 500},
        }
    }


def test_bad_input_names_the_field_but_does_not_repeat_the_value(
    app: FastAPI, client: TestClient
) -> None:
    @app.get("/year")
    def year(year: int) -> int:
        return year

    response = client.get("/year", params={"year": "secret-value"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert [field["field"] for field in error["details"]["fields"]] == ["query.year"]
    assert "secret-value" not in response.text


def test_unexpected_error_gives_nothing_away(app: FastAPI, client: TestClient) -> None:
    @app.get("/crash")
    def crash() -> None:
        raise RuntimeError("SELECT * FROM users at C:/secret/path")

    response = client.get("/crash")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Something went wrong.", "details": {}}
    }


def test_a_stopped_query_asks_for_a_smaller_question(app: FastAPI, client: TestClient) -> None:
    @app.get("/api/v1/slow")
    def slow() -> None:
        raise OperationalError("SELECT secret", {}, QueryCanceled("statement timeout"))

    response = client.get("/api/v1/slow")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "too_slow"
    assert "secret" not in response.text


def test_openapi_describes_the_routes_and_the_error_shape(client: TestClient) -> None:
    schema = client.get("/api/v1/openapi.json").json()
    assert {"/api/v1/health", "/api/v1/ready", "/api/v1/jobs"} <= set(schema["paths"])
    for path in schema["paths"].values():
        operation = path.get("get") or path["post"]
        error = operation["responses"]["default"]["content"]["application/json"]["schema"]
        assert error == {"$ref": "#/components/schemas/ErrorResponse"}
    assert client.get("/api/v1/docs").status_code == 200


def test_docs_are_off_outside_local() -> None:
    with TestClient(create_app(settings("cloud"))) as client:
        assert client.get("/api/v1/health").status_code == 200
        for path in ("/api/v1/docs", "/api/v1/openapi.json", "/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404, path


def test_env_is_strict_unless_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("AUTH_DISABLED", raising=False)
    monkeypatch.setenv("TERRASCAN_API_DATABASE_URL", NO_DATABASE)
    for name in ("ISSUER", "AUDIENCE", "JWKS_URL"):
        monkeypatch.setenv(f"TERRASCAN_AUTH_{name}", "https://issuer.test")
    monkeypatch.delenv("TERRASCAN_JOBS_PER_DAY", raising=False)
    found = ApiSettings(_env_file=None)  # type: ignore[call-arg]
    assert found.env == "cloud"
    assert found.jobs_per_day == 20  # anybody can make an account (ADR 0034)


def test_an_unknown_env_is_refused() -> None:
    with pytest.raises(ValidationError):
        settings("Local ")


def test_the_admin_url_is_never_used_instead(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TERRASCAN_API_DATABASE_URL", raising=False)
    monkeypatch.setenv("TERRASCAN_DATABASE_URL", NO_DATABASE)
    with pytest.raises(ValidationError, match="TERRASCAN_API_DATABASE_URL") as error:
        ApiSettings(_env_file=None)  # type: ignore[call-arg]
    assert "hunter2" not in str(error.value)


def test_settings_do_not_show_the_password() -> None:
    assert "hunter2" not in repr(settings())


def test_every_route_but_health_needs_a_token() -> None:
    """Deny by default: a new route is covered without adding it here (spec §15.2)."""
    app = create_app(settings("cloud"))
    checked = 0
    with TestClient(app) as client:
        for path, operations in app.openapi()["paths"].items():
            if path in ("/api/v1/health", "/api/v1/ready"):
                continue
            url = path.replace("{", "").replace("}", "")
            for method in operations:
                response = client.request(method, url)
                assert response.status_code == 401, (method, path)
                assert response.headers["www-authenticate"] == "Bearer"
                checked += 1
    assert checked >= 10


def test_large_bodies_are_refused(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(20):
            yield b" " * 100_000

    big = b" " * 1_000_001
    for content in (big, chunks()):  # with and without a content-length
        response = client.post("/api/v1/jobs", content=content)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "body_too_large"


def test_only_listed_origins_may_call_the_api(client: TestClient) -> None:
    ask = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization",
    }
    good = client.options("/api/v1/jobs", headers=ask | {"Origin": "http://localhost:5173"})
    assert good.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-credentials" not in good.headers
    bad = client.options("/api/v1/jobs", headers=ask | {"Origin": "https://evil.test"})
    assert "access-control-allow-origin" not in bad.headers


def test_responses_carry_security_headers(client: TestClient) -> None:
    for path in ("/api/v1/health", "/api/v1/nothing"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"
        assert headers["strict-transport-security"] == "max-age=63072000; includeSubDomains"
        assert headers["cross-origin-resource-policy"] == "same-origin"
