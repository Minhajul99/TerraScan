"""Logging in to Azure without passwords (ADR 0035)."""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from azure.core.credentials import AccessToken
from azure.identity import AzureCliCredential, ManagedIdentityCredential
from sqlalchemy import make_url
from sqlalchemy.exc import OperationalError

from terrascan import identity
from terrascan.db.engine import create_db_engine

AZURE = "postgresql+psycopg://id-terrascan-api@pg-x.postgres.database.azure.com/terrascan"


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    clear = identity.credential.cache_clear  # some tests replace the function
    clear()
    yield
    clear()


def test_in_azure_the_app_uses_its_managed_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://localhost:42356/msi/token")
    monkeypatch.setenv("IDENTITY_HEADER", "x")
    # A client secret must not be picked up, also when somebody sets one.
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "x")
    assert isinstance(identity.credential(), ManagedIdentityCredential)


def test_elsewhere_the_login_of_the_azure_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IDENTITY_ENDPOINT", raising=False)
    assert isinstance(identity.credential(), AzureCliCredential)


class Tokens:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    def get_token(self, *scopes: str, **_: Any) -> AccessToken:
        self.scopes += scopes
        return AccessToken(f"token-{len(self.scopes)}", 0)


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> Tokens:
    found = Tokens()
    monkeypatch.setattr(identity, "credential", lambda: found)
    return found


@pytest.fixture
def attempts(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What the driver is asked to connect with. No connection is made."""
    seen: list[dict[str, Any]] = []

    def connect(*_: Any, **values: Any) -> None:
        seen.append(values)
        raise psycopg.OperationalError("no network in unit tests")

    monkeypatch.setattr(psycopg, "connect", connect)
    return seen


def try_to_connect(url: str) -> None:
    with pytest.raises(OperationalError):
        create_db_engine(make_url(url)).connect()


def test_every_connection_gets_a_token(tokens: Tokens, attempts: list[dict[str, Any]]) -> None:
    try_to_connect(AZURE)
    try_to_connect(AZURE)
    assert [a["password"] for a in attempts] == ["token-1", "token-2"]
    assert attempts[0]["user"] == "id-terrascan-api"
    assert set(tokens.scopes) == {"https://ossrdbms-aad.database.windows.net/.default"}


def test_the_token_is_sent_only_to_a_server_with_a_valid_certificate(
    tokens: Tokens, attempts: list[dict[str, Any]]
) -> None:
    try_to_connect(f"{AZURE}?sslmode=disable")
    assert attempts[0]["sslmode"] == "verify-full"
    assert attempts[0]["sslrootcert"].endswith(".pem")


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://api@127.0.0.1/terrascan",
        "postgresql+psycopg://api@pg-x.postgres.database.azure.com.evil.test/terrascan",
        "postgresql+psycopg://api:x@db/terrascan",
    ],
)
def test_other_servers_never_get_a_token(
    tokens: Tokens, attempts: list[dict[str, Any]], url: str
) -> None:
    try_to_connect(url)
    assert not tokens.scopes
    assert "sslrootcert" not in attempts[0]


def test_azure_takes_no_password() -> None:
    url = make_url(AZURE.replace("@", ":secret@"))
    with pytest.raises(ValueError, match="password") as error:
        create_db_engine(url)
    assert "secret" not in str(error.value)
