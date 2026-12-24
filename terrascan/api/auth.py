"""Sign-in: Entra External ID tokens (spec §15.2, ADR 0013).

Every route outside terrascan/api/health.py depends on current_user.
"""

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock
from typing import Annotated, Any, Protocol

import httpx
import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from terrascan.api.errors import ApiError
from terrascan.db.models import User

logger = logging.getLogger(__name__)

LEEWAY_S = 30  # clocks differ a little
KEYS_MAX_AGE_S = 3600.0
KEYS_MIN_AGE_S = 60.0
LOCAL_USER = "local-developer"  # everyone, when AUTH_DISABLED is on


def _unauthorised() -> ApiError:
    """The same answer for every reason, so it does not help to guess."""
    return ApiError(
        401, "unauthorised", "Sign in to use this.", headers={"WWW-Authenticate": "Bearer"}
    )


class KeyStore(Protocol):
    def find(self, kid: str) -> Any | None: ...


class JwksKeys:
    """Public keys of the issuer, kept in memory.

    An unknown key id fetches them again, because issuers change keys, but at most once a
    minute. Otherwise made-up tokens could flood the issuer.
    """

    def __init__(
        self, fetch: Callable[[], dict[str, Any]], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._fetch = fetch
        self._clock = clock
        self._keys: dict[str, Any] = {}
        self._tried: float | None = None
        self._lock = Lock()

    @classmethod
    def from_url(cls, url: str) -> "JwksKeys":
        def fetch() -> dict[str, Any]:
            response = httpx.get(url, timeout=5.0, follow_redirects=False)
            response.raise_for_status()
            found: dict[str, Any] = response.json()
            return found

        return cls(fetch)

    def find(self, kid: str) -> Any | None:
        with self._lock:
            age = None if self._tried is None else self._clock() - self._tried
            limit = KEYS_MAX_AGE_S if kid in self._keys else KEYS_MIN_AGE_S
            if age is None or age > limit:
                self._refresh()
            if not self._keys:
                raise ApiError(503, "sign_in_unavailable", "Sign-in is not available right now.")
            return self._keys.get(kid)

    def _refresh(self) -> None:
        self._tried = self._clock()
        try:
            keys = jwt.PyJWKSet.from_dict(self._fetch()).keys
        except Exception as error:  # keep the old keys when the issuer is down
            logger.warning("could not fetch the sign-in keys: %s", type(error).__name__)
            return
        self._keys = {key.key_id: key.key for key in keys if key.key_id}


@dataclass(frozen=True)
class Identity:
    oid: str
    expires: float


@dataclass(frozen=True)
class TokenVerifier:
    issuer: str
    audience: str
    keys: KeyStore

    def verify(self, token: str) -> Identity:
        """Check signature, issuer, audience and dates. Anything wrong is a 401."""
        try:
            kid = jwt.get_unverified_header(token).get("kid")
            key = self.keys.find(kid) if isinstance(kid, str) else None
            if key is None:
                raise _unauthorised()
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],  # fixed: never the algorithm the token asks for
                issuer=self.issuer,
                audience=self.audience,
                leeway=LEEWAY_S,
                options={"require": ["exp", "nbf", "iss", "aud", "oid"]},
            )
        except jwt.PyJWTError:
            raise _unauthorised() from None
        oid = claims["oid"]
        if not isinstance(oid, str) or not 0 < len(oid) <= 200:
            raise _unauthorised()
        return Identity(oid, float(claims["exp"]))


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    expires: float | None  # when the token ends, None when sign-in is off


def _user_id(sessions: Callable[[], Session], oid: str) -> uuid.UUID:
    """The id of the user, who is added on their first visit."""
    query = select(User.id).where(User.entra_oid == oid)
    with sessions() as db, db.begin():
        found = db.scalar(query)
        if found is None:
            db.execute(insert(User).values(entra_oid=oid).on_conflict_do_nothing())
            found = db.scalars(query).one()
        return found


_bearer = HTTPBearer(auto_error=False)


def _signed_in(
    request: Request, credentials: HTTPAuthorizationCredentials | None, limiter: str
) -> CurrentUser:
    state = request.app.state
    if state.verifier is None:
        who = Identity(LOCAL_USER, 0.0)
    elif credentials is None:
        raise _unauthorised()
    else:
        who = state.verifier.verify(credentials.credentials)
    if not getattr(state, limiter).allow(who.oid):
        raise ApiError(
            429, "rate_limit", "Too many requests. Wait a minute.", headers={"Retry-After": "60"}
        )
    return CurrentUser(_user_id(state.sessions, who.oid), who.expires or None)


Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def current_user(request: Request, credentials: Credentials) -> CurrentUser:
    return _signed_in(request, credentials, "request_limiter")


def current_map_user(request: Request, credentials: Credentials) -> CurrentUser:
    """The same check for map tiles, with a limit of their own: one view loads dozens."""
    return _signed_in(request, credentials, "map_limiter")


SignedIn = Annotated[CurrentUser, Depends(current_user)]
MapUser = Annotated[CurrentUser, Depends(current_map_user)]
