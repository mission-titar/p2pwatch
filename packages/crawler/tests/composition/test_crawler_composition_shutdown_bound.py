"""The composition's stop: its bound, armed, fires as the shutdown deadline, and only it; the last
resort, armed at the request or at the run's error, exits the process its margin past the deadline,
in a child process, whatever holds it."""

import asyncio
import faulthandler
import re
import sys
import threading
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from datetime import timedelta
from typing import Protocol

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_run_state_store import AsyncioRunStateStore
from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from p2pwatch.application.steps.supervisor import ShutdownBoundArmer
from p2pwatch.application.use_cases.request_shutdown import RequestShutdown
from p2pwatch.composition.crawler_composition import last_resort_armed_on_exit, shutdown_bound
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError
from tests.support.child_process import run_in_a_child

# Far beyond the bound's own deadline: only a bound that never fires reaches it.
_WAIT_SECONDS = 5.0
_MARGIN_SECONDS = 2.0
# The children's: a loaded machine stalling a child up to 1.5 s past its deadline never exits it.
_CHILD_DEADLINE_SECONDS = 0.25
_CHILD_MARGIN_SECONDS = 1.75
_CHILD_EXIT_SECONDS = _CHILD_DEADLINE_SECONDS + _CHILD_MARGIN_SECONDS
_CHILD_LAST_RESORT_DELAY = timedelta(seconds=_CHILD_EXIT_SECONDS)
# A hang's, which only a bound that never exits waits out.
_HANG_SECONDS = 5 * _CHILD_EXIT_SECONDS
_EXIT_WITH_EVERY_STACK = r"Timeout \(0:00:02\)!\nThread 0x[0-9a-f]+ \(most recent call first\):\n"


class _Events:
    """What the bound does, in order: faulthandler's timer as its exit timer sets it."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def dump_traceback_later(self, timeout: float, *, exit: bool) -> None:
        self.calls.append(f"exit after {timeout:g} s, exit {exit}")

    def cancel_dump_traceback_later(self) -> None:
        self.calls.append("exit cancelled")

    def bound(self, *, deadline_seconds: float) -> AbstractAsyncContextManager[ShutdownBoundArmer]:
        exit_timer = FaulthandlerExitTimer(
            dump_traceback_later=self.dump_traceback_later,
            cancel_dump_traceback_later=self.cancel_dump_traceback_later,
            monotonic_clock=AsyncioMonotonicClock(),
            timeout=timedelta(minutes=5),
            beat=timedelta(seconds=10),
        )
        return shutdown_bound(
            deadline_seconds=deadline_seconds,
            close_margin_seconds=_MARGIN_SECONDS,
            exit_timer=exit_timer,
        )


@pytest.mark.asyncio
async def test_a_timeout_error_of_its_body_passes_through_as_it_is() -> None:
    events = _Events()

    with pytest.raises(TimeoutError, match="an amuleapi bug"):
        async with events.bound(deadline_seconds=_WAIT_SECONDS):
            raise TimeoutError("an amuleapi bug")

    assert events.calls == ["exit cancelled"]


@pytest.mark.asyncio
async def test_once_armed_its_deadline_cuts_the_body_as_a_shutdown_deadline_error() -> None:
    events = _Events()

    async with asyncio.timeout(_WAIT_SECONDS):
        with pytest.raises(ShutdownDeadlineError, match=r"cut after 0\.01 s"):
            async with events.bound(deadline_seconds=0.01) as arm_shutdown_bound:
                arm_shutdown_bound()
                await asyncio.Event().wait()

    assert events.calls == ["exit after 2.01 s, exit True", "exit cancelled"]


@pytest.mark.asyncio
async def test_armed_its_exit_comes_its_margin_past_the_deadline_unless_it_closes_in_time() -> None:
    events = _Events()

    async with events.bound(deadline_seconds=_WAIT_SECONDS) as arm_shutdown_bound:
        arm_shutdown_bound()

    assert events.calls == ["exit after 7 s, exit True", "exit cancelled"]


def _child_exit_timer() -> FaulthandlerExitTimer:
    return FaulthandlerExitTimer(
        dump_traceback_later=faulthandler.dump_traceback_later,
        cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
        monotonic_clock=AsyncioMonotonicClock(),
        timeout=timedelta(minutes=5),
        beat=timedelta(seconds=10),
    )


def _child_bound() -> AbstractAsyncContextManager[ShutdownBoundArmer]:
    return shutdown_bound(
        deadline_seconds=_CHILD_DEADLINE_SECONDS,
        close_margin_seconds=_CHILD_MARGIN_SECONDS,
        exit_timer=_child_exit_timer(),
    )


def _request_the_child_s_shutdown() -> None:
    """As the node does, its last resort armed the deadline plus the margin away."""
    RequestShutdown(
        AsyncioRunStateStore(loop=asyncio.get_running_loop()),
        last_resort_exit=_child_exit_timer(),
        last_resort_delay=_CHILD_LAST_RESORT_DELAY,
    ).request_shutdown()


class _Bounded(Protocol):
    async def __call__(self) -> None: ...


@asynccontextmanager
async def _closing_after(seconds: float) -> AsyncIterator[None]:
    """A close nested in the bound, whose exit waits ``seconds`` on the loop."""
    try:
        yield
    finally:
        await AsyncioMonotonicClock().sleep(timedelta(seconds=seconds))


def _run_then_hold(bounded: _Bounded) -> None:
    """Runs ``bounded``, writes the deadline's error if it raised one, then holds the main thread
    past the exit, which comes unless the bound cancelled it."""
    try:
        asyncio.run(bounded())
    except ShutdownDeadlineError as error:
        print(error, file=sys.stderr)
    threading.Event().wait(1.5 * _CHILD_EXIT_SECONDS)


def hold_the_main_thread_once_requested() -> None:
    async def holding() -> None:
        _request_the_child_s_shutdown()
        threading.Event().wait(_HANG_SECONDS)

    _run_then_hold(holding)


def hang_a_close_once_the_body_raised() -> None:
    async def raising() -> None:
        with suppress(RuntimeError):
            async with (
                _closing_after(_HANG_SECONDS),
                last_resort_armed_on_exit(_child_exit_timer(), delay=_CHILD_LAST_RESORT_DELAY),
            ):
                raise RuntimeError("a bug of the run")

    _run_then_hold(raising)


def hang_an_exit_once_the_deadline_cut_another() -> None:
    async def hanging() -> None:
        async with (
            _child_bound() as arm_shutdown_bound,
            _closing_after(_HANG_SECONDS),
            _closing_after(_HANG_SECONDS),
        ):
            arm_shutdown_bound()

    _run_then_hold(hanging)


def hang_an_exit_once_the_deadline_cut_the_body() -> None:
    async def hanging() -> None:
        async with _child_bound() as arm_shutdown_bound, _closing_after(_HANG_SECONDS):
            arm_shutdown_bound()
            await AsyncioMonotonicClock().sleep(timedelta(seconds=_HANG_SECONDS))

    _run_then_hold(hanging)


def cut_an_exit_and_close_the_others_in_time() -> None:
    async def cut() -> None:
        async with (
            _child_bound() as arm_shutdown_bound,
            _closing_after(0),
            _closing_after(_HANG_SECONDS),
            _closing_after(0),
        ):
            arm_shutdown_bound()

    _run_then_hold(cut)


def end_the_body_in_time() -> None:
    async def in_time() -> None:
        async with _child_bound() as arm_shutdown_bound, _closing_after(0):
            arm_shutdown_bound()

    _run_then_hold(in_time)


def test_a_main_thread_held_once_requested_exits_1_past_the_margin_with_every_stack() -> None:
    child = run_in_a_child(hold_the_main_thread_once_requested)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr
    assert " in holding\n" in child.stderr


def test_a_close_hanging_once_the_body_raised_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hang_a_close_once_the_body_raised)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_an_exit_hanging_once_the_deadline_cut_another_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hang_an_exit_once_the_deadline_cut_another)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_an_exit_hanging_once_the_deadline_cut_the_body_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hang_an_exit_once_the_deadline_cut_the_body)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_a_deadline_cutting_one_exit_the_others_closing_in_time_runs_on_past_the_margin() -> None:
    child = run_in_a_child(cut_an_exit_and_close_the_others_in_time)

    assert (child.returncode, child.stderr) == (0, "cut after 0.25 s\n")


def test_a_body_ending_in_time_runs_on_past_the_margin() -> None:
    child = run_in_a_child(end_the_body_in_time)

    assert (child.returncode, child.stderr) == (0, "")
