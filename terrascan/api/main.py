"""The API application. Start it with: python -m terrascan.api"""

from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, sessionmaker

from terrascan import __version__
from terrascan.api import (
    areas,
    assets,
    events,
    fires,
    health,
    jobs,
    layers,
    recovery,
    windows,
)
from terrascan.api.auth import JwksKeys, TokenVerifier
from terrascan.api.errors import ErrorResponse, add_error_handlers
from terrascan.api.limits import RateLimiter
from terrascan.api.middleware import BodyLimit, SecurityHeaders
from terrascan.api.settings import ApiSettings
from terrascan.db.engine import create_db_engine

PREFIX = "/api/v1"


def _verifier(settings: ApiSettings) -> TokenVerifier | None:
    """None only when sign-in is off, which ApiSettings allows in local alone."""
    if settings.auth_disabled:
        return None
    issuer, audience = settings.auth_issuer, settings.auth_audience
    url = settings.auth_jwks_url
    if not (issuer and audience and url):
        raise ValueError("sign-in is not configured")
    return TokenVerifier(issuer, audience, JwksKeys.from_url(url))


def create_app(settings: ApiSettings | None = None) -> FastAPI:
    settings = settings or ApiSettings()  # type: ignore[call-arg]  # filled from the environment
    engine = create_db_engine(settings.sqlalchemy_url())
    titiler = (
        httpx.AsyncClient(base_url=settings.titiler_url, timeout=15.0, follow_redirects=False)
        if settings.titiler_url
        else None
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if titiler is not None:
            await titiler.aclose()
        engine.dispose()

    app = FastAPI(
        title="TerraScan API",
        version=__version__,
        lifespan=lifespan,
        # The docs are public only on a developer's machine (spec §15.9).
        openapi_url=f"{PREFIX}/openapi.json" if settings.is_local else None,
        docs_url=f"{PREFIX}/docs",
        redoc_url=None,
        responses={"default": {"model": ErrorResponse, "description": "Error"}},
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = sessionmaker(engine, class_=Session, expire_on_commit=False)
    app.state.verifier = _verifier(settings)
    app.state.request_limiter = RateLimiter(settings.requests_per_minute)
    app.state.map_limiter = RateLimiter(settings.map_tiles_per_minute)
    app.state.open_streams = Counter()
    app.state.titiler = titiler
    add_error_handlers(app)
    # The last one added runs first.
    app.add_middleware(BodyLimit)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(SecurityHeaders)
    for module in (health, fires, areas, windows, jobs, events, layers, assets, recovery):
        app.include_router(module.router, prefix=PREFIX)
    return app
