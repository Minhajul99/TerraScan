"""Running a function in a process that can be killed."""

import operator
import os
import time

import pytest

from terrascan.pipeline.isolate import IsolatedTimeoutError, run_isolated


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
