"""JSON logs with a job id and without secrets (spec §14, §15.6)."""

import json
import logging
import sys

import pytest

from terrascan.logs import JsonFormatter, job_context, redact, setup_logging


def line(message: str, *args: object, exc: bool = False) -> dict[str, object]:
    info = sys.exc_info() if exc else None
    record = logging.LogRecord("test", logging.INFO, __file__, 1, message, args, info)
    result: dict[str, object] = json.loads(JsonFormatter().format(record))
    return result


@pytest.mark.parametrize(
    "secret",
    [
        "Authorization: Bearer abc.def.ghi",
        "{'authorization': 'Bearer abc.def.ghi'}",
        "token eyJhbGciOi.eyJvaWQiOi.c2lnbmF0dXJl",
        "https://x.blob.core.windows.net/a.tif?sv=1&sig=abc.def.ghi&se=2",
        "postgresql://api:abc.def.ghi@db:5432/terrascan",
    ],
)
def test_secrets_are_hidden(secret: str) -> None:
    hidden = redact(f"before {secret} after")
    assert "abc.def.ghi" not in hidden
    assert "c2lnbmF0dXJl" not in hidden
    assert hidden.startswith("before ")
    assert hidden.endswith("after")


def test_a_line_is_json_with_the_job_id() -> None:
    assert "job_id" not in line("no job")
    with job_context("job-1"):
        found = line("tile %s done", "32622-0128-2084")
    assert found["message"] == "tile 32622-0128-2084 done"
    assert (found["job_id"], found["level"]) == ("job-1", "INFO")


def test_tracebacks_are_kept_but_redacted() -> None:
    try:
        raise RuntimeError("GET https://x/a.tif?sig=abc.def.ghi failed")
    except RuntimeError:
        found = line("failed", exc=True)
    assert "RuntimeError" in str(found["error"])
    assert "abc.def.ghi" not in str(found["error"])


def test_libraries_do_not_log_every_request() -> None:
    root = logging.getLogger()
    before, level = root.handlers[:], root.level
    try:
        setup_logging()
        for name in ("httpx", "azure.core.pipeline.policies.http_logging_policy", "azure.identity"):
            assert not logging.getLogger(name).isEnabledFor(logging.INFO)
    finally:
        root.handlers[:] = before
        root.setLevel(level)
