"""Liveness and readiness. These routes need no sign-in (spec §15.2)."""

import logging
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from terrascan.api.errors import ApiError
from terrascan.db.engine import is_admin

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


class Status(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/health")
def health() -> Status:
    """The process is running. It does not check the database."""
    return Status()


@router.get("/ready")
def ready(request: Request) -> Status:
    """The database answers, and the API is not connected as an admin (spec §15.7)."""
    engine: Engine = request.app.state.engine
    try:
        with engine.connect() as connection:
            admin = is_admin(connection)
    except SQLAlchemyError as error:
        # The type only: the full error can hold the host and user name.
        logger.error("database check failed: %s", type(error).__name__)
        raise ApiError(503, "not_ready", "The database is not available.") from None
    if admin:
        logger.error("the API is connected as a database admin, use its own login")
        raise ApiError(503, "not_ready", "The database login is not allowed.")
    return Status()
