"""The watchdog over faulthandler: its timer's calls on a virtual loop, then the real one in a child
process, which it stops."""

import asyncio
import faulthandler
import re
import subprocess
import sys
import threading
from datetime import timedelta
from pathlib import Path
from typing import Protocol

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.faulthandler_loop_watchdog import FaulthandlerLoopWatchdog
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.support.virtual_time import VirtualLoop

_PACKAGE_DIRECTORY = Path(__file__).resolve().parents[3]
# The child's, short so that its test is.
_TIMEOUT = timedelta(seconds=0.5)
# A turning child's: a loaded machine stalling its loop up to 1.8 s never reads as a freeze.
_TURNING_TIMEOUT = timedelta(seconds=2)


class _FaulthandlerTimer:
    """faulthandler's timer as the watchdog sets it, each call kept with the loop's time."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.calls: list[str] = []

    def dump_traceback_later(self, timeout: float, *, exit: bool) -> None:
        self.calls.append(f"at {self._loop.time():g} s: set to {timeout:g} s, exit {exit}")

    def cancel_dump_traceback_later(self) -> None:
        self.calls.append(f"at {self._loop.time():g} s: cancelled")

    def watchdog(self) -> FaulthandlerLoopWatchdog:
        return FaulthandlerLoopWatchdog(
            dump_traceback_later=self.dump_traceback_later,
            cancel_dump_traceback_later=self.cancel_dump_traceback_later,
            timeout=timedelta(minutes=5),
            beat=timedelta(seconds=10),
        )


def test_arming_sets_faulthandler_s_timer_to_exit_once_the_timeout_passes(
    virtual_loop: VirtualLoop,
) -> None:
    timer = _FaulthandlerTimer(virtual_loop)

    async def calls_once_armed() -> list[str]:
        with timer.watchdog().exit_if_the_loop_freezes():
            return list(timer.calls)

    calls = virtual_loop.run_until_complete(calls_once_armed())

    assert calls == ["at 0 s: set to 300 s, exit True"]


def test_each_beat_of_the_loop_sets_the_timer_again(virtual_loop: VirtualLoop) -> None:
    timer, clock = _FaulthandlerTimer(virtual_loop), FakeLoopMonotonicClock(virtual_loop)

    async def calls_armed_for_25_s() -> list[str]:
        with timer.watchdog().exit_if_the_loop_freezes():
            await clock.sleep(timedelta(seconds=25))
            return list(timer.calls)

    calls = virtual_loop.run_until_complete(calls_armed_for_25_s())

    assert calls == [
        "at 0 s: set to 300 s, exit True",
        "at 10 s: set to 300 s, exit True",
        "at 20 s: set to 300 s, exit True",
    ]


def test_disarming_cancels_the_timer_and_the_beats(virtual_loop: VirtualLoop) -> None:
    timer, clock = _FaulthandlerTimer(virtual_loop), FakeLoopMonotonicClock(virtual_loop)

    async def armed_for_15_s_then_30_s_disarmed() -> None:
        with timer.watchdog().exit_if_the_loop_freezes():
            await clock.sleep(timedelta(seconds=15))
        await clock.sleep(timedelta(seconds=30))

    virtual_loop.run_until_complete(armed_for_15_s_then_30_s_disarmed())

    assert timer.calls == [
        "at 0 s: set to 300 s, exit True",
        "at 10 s: set to 300 s, exit True",
        "at 15 s: cancelled",
    ]


def test_a_raise_out_of_the_context_disarms_too(virtual_loop: VirtualLoop) -> None:
    timer, clock = _FaulthandlerTimer(virtual_loop), FakeLoopMonotonicClock(virtual_loop)

    async def raising_once_armed_5_s() -> None:
        with timer.watchdog().exit_if_the_loop_freezes():
            await clock.sleep(timedelta(seconds=5))
            raise KeyError("results")

    with pytest.raises(KeyError):
        virtual_loop.run_until_complete(raising_once_armed_5_s())
    virtual_loop.run_until_complete(clock.sleep(timedelta(seconds=30)))

    assert timer.calls == ["at 0 s: set to 300 s, exit True", "at 5 s: cancelled"]


def _real_watchdog(timeout: timedelta) -> FaulthandlerLoopWatchdog:
    return FaulthandlerLoopWatchdog(
        dump_traceback_later=faulthandler.dump_traceback_later,
        cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
        timeout=timeout,
        beat=timeout / 10,
    )


def freeze_the_loop() -> None:
    """Arms the watchdog, then holds the loop for 10 timeouts on an event never set."""

    async def frozen() -> None:
        with _real_watchdog(_TIMEOUT).exit_if_the_loop_freezes():
            threading.Event().wait(10 * _TIMEOUT.total_seconds())

    asyncio.run(frozen())


def turn_the_loop_past_the_timeout() -> None:
    """Arms the watchdog, then sleeps on the loop for 2 timeouts."""

    async def turning() -> None:
        with _real_watchdog(_TURNING_TIMEOUT).exit_if_the_loop_freezes():
            await AsyncioMonotonicClock().sleep(2 * _TURNING_TIMEOUT)

    asyncio.run(turning())


def freeze_the_loop_once_disarmed() -> None:
    """Arms then disarms the watchdog, then holds the loop for 2 timeouts."""

    async def disarmed() -> None:
        with _real_watchdog(_TIMEOUT).exit_if_the_loop_freezes():
            pass
        threading.Event().wait(2 * _TIMEOUT.total_seconds())

    asyncio.run(disarmed())


class _Scenario(Protocol):
    __name__: str

    def __call__(self) -> None: ...


def _run_in_a_child(scenario: _Scenario) -> subprocess.CompletedProcess[str]:
    """Runs ``scenario`` in a Python of its own, its exit code and its stderr kept."""
    return subprocess.run(
        [
            sys.executable,
            "-c",
            f"from {__name__} import {scenario.__name__}; {scenario.__name__}()",
        ],
        cwd=_PACKAGE_DIRECTORY,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack() -> None:
    child = _run_in_a_child(freeze_the_loop)

    assert child.returncode == 1, child.stderr
    assert re.match(
        r"Timeout \(0:00:00\.500000\)!\nThread 0x[0-9a-f]+ \(most recent call first\):\n",
        child.stderr,
    ), child.stderr
    assert " in frozen\n" in child.stderr


def test_a_loop_turning_past_the_timeout_runs_on() -> None:
    child = _run_in_a_child(turn_the_loop_past_the_timeout)

    assert (child.returncode, child.stderr) == (0, "")


def test_a_loop_frozen_once_disarmed_runs_on() -> None:
    child = _run_in_a_child(freeze_the_loop_once_disarmed)

    assert (child.returncode, child.stderr) == (0, "")
