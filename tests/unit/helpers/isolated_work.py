"""What test_isolate.py runs in another process."""

import os
import time
from collections.abc import Callable, Iterator


def count(alive: Callable[[], None], last: int, pause: float = 0) -> Iterator[int]:
    for n in range(last):
        time.sleep(pause)
        alive()
        yield n


def quiet(alive: Callable[[], None], signs: int) -> Iterator[int]:
    """Gives signs of life for longer than the limit, and then hangs."""
    yield 1
    for _ in range(signs):
        time.sleep(0.5)
        alive()
    yield 2
    time.sleep(600)


def breaks(_: Callable[[], None], how: str) -> Iterator[int]:
    yield 1
    if how == "crash":
        os._exit(3)
    raise ValueError("no image")
