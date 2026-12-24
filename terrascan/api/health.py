"""Liveness and readiness. These routes need no sign-in (spec §15.2)."""

import logging
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from terrascan.api.errors import ApiError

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
    query = text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    try:
        with engine.connect() as connection:
            is_admin = connection.execute(query).scalar_one()
    except SQLAlchemyError as error:
        # The type only: the full error can hold the host and user name.
        logger.error("database check failed: %s", type(error).__name__)
        raise ApiError(503, "not_ready", "The database is not available.") from None
    if is_admin:
        logger.error("the API is connected as a database superuser, use its own login")
        raise ApiError(503, "not_ready", "The database login is not allowed.")
    return Status()
