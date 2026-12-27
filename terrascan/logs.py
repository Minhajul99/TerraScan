"""Structured logs for the API and the workers (spec §14).

One JSON object per line, with the job id where there is one. Tokens, signatures and
passwords are cut out of every line (spec §15.6).
"""

import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

_job_id: ContextVar[str | None] = ContextVar("job_id", default=None)

_SECRETS = (
    (re.compile(r"\?[^\s'\"]*\bsig=[^\s'\"]*"), "?<signature hidden>"),
    (re.compile(r"(?i)\bbearer\s+[^\s'\",]+"), "Bearer <hidden>"),
    (re.compile(r"\beyJ[\w-]*\.[\w-]*\.?[\w-]*"), "<token hidden>"),
    (re.compile(r"(://[^:/\s@]*):[^@\s]*@"), r"\1:<hidden>@"),
)


def hide_signatures(text: str) -> str:
    """Cut the query string off every signed URL. SAS URLs must never be logged (spec §15)."""
    pattern, replacement = _SECRETS[0]
    return pattern.sub(replacement, text)


def redact(text: str) -> str:
    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)
    return text


@contextmanager
def job_context(job_id: object) -> Iterator[None]:
    """Put the job id on every line logged inside."""
    token = _job_id.set(str(job_id))
    try:
        yield
    finally:
        _job_id.reset(token)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if job_id := _job_id.get():
            line["job_id"] = job_id
        if record.exc_info:
            line["error"] = redact(self.formatException(record.exc_info))
        return json.dumps(line, ensure_ascii=False)


def setup_logging(level: int = logging.INFO) -> None:
    """Send every logger through the JSON formatter, including the ones of uvicorn."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # One line or more per HTTP request, with the full URL.
    for name in ("httpx", "azure"):
        logging.getLogger(name).setLevel(logging.WARNING)
