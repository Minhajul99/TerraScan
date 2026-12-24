"""Token checks and the startup guard (spec §15.2). The issuer here is a local test issuer."""

import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError

from terrascan.api.auth import JwksKeys, TokenVerifier
from terrascan.api.errors import ApiError
from terrascan.api.settings import ApiSettings

ISSUER, AUDIENCE = "https://issuer.test/v2.0", "terrascan-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
URL = "postgresql://api:x@127.0.0.1:1/terrascan"


class OneKey:
    def find(self, kid: str) -> Any:
        return KEY.public_key() if kid == "k1" else None


VERIFIER = TokenVerifier(ISSUER, AUDIENCE, OneKey())


def token(key: Any = KEY, kid: str = "k1", algorithm: str = "RS256", **changes: Any) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "oid": "user-1",
        "nbf": now - 10,
        "exp": now + 600,
    } | changes
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid})


def test_a_good_token_gives_the_user_and_the_expiry() -> None:
    who = VERIFIER.verify(token())
    assert who.oid == "user-1"
    assert who.expires > time.time()


@pytest.mark.parametrize(
    "bad",
    [
        token(key=OTHER),
        token(kid="unknown"),
        token(iss="https://evil.test"),
        token(aud="another-api"),
        token(exp=int(time.time()) - 120),
        token(nbf=int(time.time()) + 120),
        token(exp=None),
        token(nbf=None),
        token(aud=None),
        token(iss=None),
        token(oid=None),
        token(oid=""),
        token(oid=7),
        token(key="s" * 40, algorithm="HS256"),
        jwt.encode({"oid": "user-1"}, None, algorithm="none", headers={"kid": "k1"}),
        "not-a-token",
        "",
    ],
)
def test_bad_tokens_get_401_without_a_reason(bad: str) -> None:
    with pytest.raises(ApiError) as caught:
        VERIFIER.verify(bad)
    assert caught.value.status == 401
    assert caught.value.error.message == "Sign in to use this."
    assert caught.value.headers == {"WWW-Authenticate": "Bearer"}


def jwk(kid: str) -> dict[str, Any]:
    return jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True) | {"kid": kid}


def test_unknown_key_ids_do_not_fetch_the_keys_every_time() -> None:
    """Otherwise anyone could make the API call the issuer once per request."""
    now, fetches = [0.0], []

    def fetch() -> dict[str, Any]:
        fetches.append(now[0])
        return {"keys": [jwk("k1" if len(fetches) == 1 else "k2")]}

    keys = JwksKeys(fetch, clock=lambda: now[0])
    assert keys.find("k1") is not None
    assert all(keys.find(f"wrong-{n}") is None for n in range(20))
    assert len(fetches) == 1
    now[0] = 61.0  # the issuer changed its key
    assert keys.find("k2") is not None
    assert keys.find("k1") is None
    assert len(fetches) == 2


def test_old_keys_are_used_while_the_issuer_is_down() -> None:
    now, down = [0.0], [False]

    def fetch() -> dict[str, Any]:
        if down[0]:
            raise OSError("no route")
        return {"keys": [jwk("k1")]}

    keys = JwksKeys(fetch, clock=lambda: now[0])
    assert keys.find("k1") is not None
    now[0], down[0] = 4000.0, True
    assert keys.find("k1") is not None


def test_no_keys_at_all_is_503_not_401() -> None:
    def fetch() -> dict[str, Any]:
        raise OSError("no route")

    with pytest.raises(ApiError) as caught:
        JwksKeys(fetch).find("k1")
    assert caught.value.status == 503


def settings(**changes: Any) -> ApiSettings:
    values = {
        "ENV": "cloud",
        "TERRASCAN_API_DATABASE_URL": URL,
        "TERRASCAN_AUTH_ISSUER": ISSUER,
        "TERRASCAN_AUTH_AUDIENCE": AUDIENCE,
        "TERRASCAN_AUTH_JWKS_URL": "https://issuer.test/keys",
        "TERRASCAN_CORS_ORIGINS": [],
    }
    return ApiSettings.model_validate(values | changes)


def test_auth_disabled_works_only_in_local() -> None:
    assert settings(ENV="local", AUTH_DISABLED=True).auth_disabled
    with pytest.raises(ValidationError, match="AUTH_DISABLED"):
        settings(AUTH_DISABLED=True)


@pytest.mark.parametrize("missing", ["ISSUER", "AUDIENCE", "JWKS_URL"])
@pytest.mark.parametrize("env", ["local", "cloud"])
def test_sign_in_must_be_configured(env: str, missing: str) -> None:
    with pytest.raises(ValidationError, match="TERRASCAN_AUTH"):
        settings(ENV=env, **{f"TERRASCAN_AUTH_{missing}": None})


def test_keys_come_over_https() -> None:
    with pytest.raises(ValidationError, match="https"):
        settings(TERRASCAN_AUTH_JWKS_URL="http://issuer.test/keys")


@pytest.mark.parametrize("origin", ["*", "https://*.example.com", "http://app.example.com", "null"])
def test_open_cors_origins_are_refused(origin: str) -> None:
    with pytest.raises(ValidationError, match="CORS"):
        settings(TERRASCAN_CORS_ORIGINS=[origin])
