"""Running a function in a process that can be killed."""

import importlib
import operator
import os
import time
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from terrascan.pipeline import isolate
from terrascan.pipeline.isolate import IsolatedTimeoutError, run_isolated, run_many


def test_returns_the_result() -> None:
    assert run_isolated(operator.add, 2, 3, timeout_s=60) == 5


def test_an_exception_is_passed_on() -> None:
    with pytest.raises(RuntimeError, match="ZeroDivisionError"):
        run_isolated(operator.floordiv, 1, 0, timeout_s=60)


def test_a_hang_is_killed() -> None:
    start = time.monotonic()
    with pytest.raises(IsolatedTimeoutError, match="2 attempts"):
        run_isolated(time.sleep, 600, timeout_s=1)
    assert time.monotonic() - start < 30


def test_a_crash_ends_the_wait_at_once() -> None:
    start = time.monotonic()
    with pytest.raises(IsolatedTimeoutError):
        run_isolated(os._exit, 3, timeout_s=600, attempts=1)
    assert time.monotonic() - start < 60


@pytest.fixture
def work(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Functions that the other process can import. It gets our sys.path."""
    monkeypatch.syspath_prepend(str(Path(__file__).parent / "helpers"))
    return importlib.import_module("isolated_work")


def test_many_results_come_one_by_one(work: Any) -> None:
    assert list(run_many(work.count, 3, timeout_s=60)) == [0, 1, 2]


def test_signs_of_life_keep_it_running_until_it_hangs(work: Any) -> None:
    results = run_many(work.quiet, 6, timeout_s=2)
    assert [next(results), next(results)] == [1, 2]
    with pytest.raises(IsolatedTimeoutError, match="no sign of life"):
        next(results)


def test_what_came_before_a_crash_or_an_error_counts(work: Any) -> None:
    for how, error in (("crash", IsolatedTimeoutError), ("error", RuntimeError)):
        results = run_many(work.breaks, how, timeout_s=60)
        assert next(results) == 1
        with pytest.raises(error):
            next(results)


def test_a_stop_ends_it_at_once_without_an_error(work: Any) -> None:
    seen: list[int] = []
    start = time.monotonic()
    for value in run_many(work.count, 600, 0.2, timeout_s=60, stopped=lambda: len(seen) >= 2):
        seen.append(value)
    assert seen == [0, 1]
    assert time.monotonic() - start < 30


def test_the_fork_server_also_loads_the_modules_of_later_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the first call decides what the server has loaded, whichever function that is."""
    context = Mock()
    monkeypatch.setattr(isolate, "get_all_start_methods", lambda: ["spawn", "forkserver"])
    monkeypatch.setattr(isolate, "get_context", lambda _: context)
    monkeypatch.setattr(isolate, "_preloaded", [])
    isolate.preload("terrascan.worker.loop")
    isolate._context(isolate.run_isolated)
    context.set_forkserver_preload.assert_called_once_with(
        ["terrascan.worker.loop", "terrascan.pipeline.isolate"]
    )
