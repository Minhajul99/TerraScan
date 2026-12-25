"""One shape for every error (spec §12). Errors never show SQL, paths or input (spec §15.3)."""

from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import QueryCanceled
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorDetail


class ApiError(Exception):
    """An error for the client. The message and details are sent as they are."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.headers = headers
        self.error = ErrorDetail(code=code, message=message, details=details or {})


def error_response(
    status: int, error: ErrorDetail, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(ErrorResponse(error=error).model_dump(mode="json"), status, headers)


async def _api_error(_: Request, error: ApiError) -> JSONResponse:
    return error_response(error.status, error.error, error.headers)


async def _http_error(_: Request, error: HTTPException) -> JSONResponse:
    """Errors of the framework itself, such as an unknown path."""
    status = HTTPStatus(error.status_code)
    return error_response(
        status, ErrorDetail(code=status.name.lower(), message=status.phrase), error.headers
    )


async def _invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    # Only the field and the reason. The rejected value stays out of the response.
    fields = [
        {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
        for item in error.errors()
    ]
    return error_response(
        422,
        ErrorDetail(
            code="invalid_request", message="The request is not valid.", details={"fields": fields}
        ),
    )


async def _database_error(request: Request, error: OperationalError) -> JSONResponse:
    if not isinstance(error.orig, QueryCanceled):
        raise error
    return error_response(
        503,
        ErrorDetail(code="too_slow", message="This took too long. Ask for a smaller area."),
    )


async def _unexpected(_: Request, __: Exception) -> JSONResponse:
    # Starlette raises the error again after this response, so the server logs it.
    return error_response(500, ErrorDetail(code="internal_error", message="Something went wrong."))


def add_error_handlers(app: FastAPI) -> None:
    app.exception_handler(ApiError)(_api_error)
    app.exception_handler(HTTPException)(_http_error)
    app.exception_handler(RequestValidationError)(_invalid_request)
    app.exception_handler(OperationalError)(_database_error)
    app.exception_handler(Exception)(_unexpected)
