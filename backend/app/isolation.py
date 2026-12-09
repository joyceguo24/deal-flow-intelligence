"""Run the parsing of an untrusted file in a child process that can be stopped.

A crafted PDF can keep a parser busy for minutes. A thread cannot be stopped, so a time
limit on a thread only stops the waiting; a process can be killed.
"""

import contextlib
import multiprocessing
import sys
import threading
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

MAX_CONCURRENT = 2
MAX_CHILD_BYTES = 2 * 1024**3
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)


class TimedOut(Exception):
    """The work did not finish in time and was stopped."""


class Crashed(Exception):
    """The child process ended without an answer (for example, it ran out of memory)."""


def _limit_memory() -> None:
    """Cap the child's address space, so that a file built to expand without end (a PDF
    with a stream that inflates to gigabytes) ends this child and not the worker beside it.
    Linux only: other systems do not enforce this limit reliably."""
    if sys.platform != "linux":
        return
    import resource

    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (MAX_CHILD_BYTES, MAX_CHILD_BYTES))


def _child(conn: Connection, func: Callable[..., Any], args: tuple[Any, ...]) -> None:
    _limit_memory()
    try:
        outcome: tuple[str, Any] = ("ok", func(*args))
    except MemoryError:
        conn.close()  # no answer: the parent reports Crashed
        return
    except Exception as exc:
        outcome = ("error", exc)
    try:
        conn.send(outcome)
    except Exception as exc:  # the result or the exception cannot be pickled
        conn.send(("error", RuntimeError(f"{type(exc).__name__}: {exc}")))
    finally:
        conn.close()


def run_limited(func: Callable[..., Any], *args: Any, timeout: float) -> Any:
    """`func(*args)` in a child process. Raises what it raised, or TimedOut or Crashed.

    `func` must be a module-level function, and its arguments and result must pickle. At
    most MAX_CONCURRENT children run at once in this process; other callers wait.
    """
    context = multiprocessing.get_context("spawn")  # safe to start from a thread
    receiver, sender = context.Pipe(duplex=False)
    with _slots:
        process = context.Process(target=_child, args=(sender, func, args), daemon=True)
        process.start()
        sender.close()
        try:
            if not receiver.poll(timeout):
                raise TimedOut
            try:
                kind, value = receiver.recv()
            except EOFError as exc:
                raise Crashed from exc
        finally:
            if process.is_alive():
                process.join(1)
            if process.is_alive():
                process.kill()
                process.join()
            receiver.close()
    if kind == "error":
        raise value
    return value
