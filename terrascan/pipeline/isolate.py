"""Run a function in a process of its own that can be killed.

A native library can hang for good, as image loading did in M1 (docs/reviews/M1.md). A thread
cannot be stopped from outside, a process can.
"""

from collections.abc import Callable
from multiprocessing import get_all_start_methods, get_context
from multiprocessing.connection import Connection
from multiprocessing.context import BaseContext
from typing import Any


class IsolatedTimeoutError(RuntimeError):
    """The function did not finish in any attempt."""


def _child(pipe: Connection, func: Callable[..., Any], args: tuple[Any, ...]) -> None:
    try:
        result = (True, func(*args))
    except Exception as error:
        result = (False, f"{type(error).__name__}: {error}")
    pipe.send(result)


def _context(func: Callable[..., Any]) -> BaseContext:
    """How to start the process.

    A new Python has to import everything again, which takes over a second. Where the system
    has a fork server, that server imports the module of func once, and each process is a copy
    of it. The server only imports. It never opens a file or a connection that a copy could
    share by mistake.
    """
    if "forkserver" not in get_all_start_methods():  # Windows
        return get_context("spawn")
    context = get_context("forkserver")
    # Only the first call counts. Later ones find the server running.
    context.set_forkserver_preload([func.__module__])
    return context


def run_isolated[T](
    func: Callable[..., T], *args: object, timeout_s: float, attempts: int = 2
) -> T:
    """Call func(*args) in a new process. Kill it after timeout_s and try again.

    func must be importable (no lambda) and its result picklable. An exception in func is
    raised here as RuntimeError and is not tried again.
    """
    context: Any = _context(func)
    for _ in range(attempts):
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_child, args=(sender, func, args), daemon=True)
        process.start()
        sender.close()  # so that a crash of the child ends the wait at once
        try:
            if receiver.poll(timeout_s):
                ok, value = receiver.recv()
                if not ok:
                    raise RuntimeError(value)
                result: T = value
                return result
        except EOFError:
            pass  # the child crashed
        finally:
            process.kill()
            process.join()
            receiver.close()
    raise IsolatedTimeoutError(f"no result after {attempts} attempts of {timeout_s:g} s")
