import os
import time

import pytest

from app.isolation import Crashed, TimedOut, run_limited
from app.parsing.decks import ParseError


def double(value: int) -> int:
    return value * 2


def refuse(message: str) -> None:
    raise ParseError(message)


def hang(seconds: float) -> None:
    time.sleep(seconds)


def die() -> None:
    os._exit(3)


def unpicklable():
    return lambda: None


def test_the_result_comes_back():
    assert run_limited(double, 21, timeout=30) == 42


def test_an_error_in_the_child_is_raised_here_with_its_type_and_message():
    with pytest.raises(ParseError, match="no text layer"):
        run_limited(refuse, "This PDF has no text layer.", timeout=30)


def test_work_that_runs_too_long_is_stopped():
    started = time.monotonic()

    with pytest.raises(TimedOut):
        run_limited(hang, 60, timeout=0.5)

    assert time.monotonic() - started < 20


def test_a_child_that_dies_is_reported():
    with pytest.raises(Crashed):
        run_limited(die, timeout=30)


def test_a_result_that_cannot_be_sent_is_an_error_not_a_hang():
    with pytest.raises(RuntimeError):
        run_limited(unpicklable, timeout=30)
