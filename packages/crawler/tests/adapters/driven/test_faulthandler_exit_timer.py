"""The exit timer over faulthandler: its timer's calls on a virtual loop, then the real one in a
child process, which it stops."""

import asyncio
import faulthandler
import re
import threading
from datetime import timedelta
from typing import Protocol

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.support.child_process import run_in_a_child
from tests.support.virtual_time import running_virtual_loop

# The child's, short so that its test is.
_TIMEOUT = timedelta(seconds=0.5)
# A turning child's: a loaded machine stalling its loop up to 1.8 s never reads as a freeze.
_TURNING_TIMEOUT = timedelta(seconds=2)


class _Interleaved(Protocol):
    def __call__(self) -> None: ...


class _FaulthandlerTimer:
    """faulthandler's timer as the watchdog sets it, each call kept with the loop's time, once
    ``interleaved``, if any, has run inside it, as another thread or a signal's handler would."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.calls: list[str] = []
        self.files: list[int] = []
        self.interleaved: _Interleaved | None = None

    def dump_traceback_later(self, timeout: float, *, exit: bool, file: int) -> None:
        self._interleave()
        self.calls.append(f"at {self._loop.time():g} s: set to {timeout:g} s, exit {exit}")
        self.files.append(file)

    def cancel_dump_traceback_later(self) -> None:
        self._interleave()
        self.calls.append(f"at {self._loop.time():g} s: cancelled")

    def _interleave(self) -> None:
        interleaved, self.interleaved = self.interleaved, None
        if interleaved is not None:
            interleaved()

    def exit_timer(self) -> FaulthandlerExitTimer:
        return FaulthandlerExitTimer(
            dump_traceback_later=self.dump_traceback_later,
            cancel_dump_traceback_later=self.cancel_dump_traceback_later,
            monotonic_clock=FakeLoopMonotonicClock(self._loop),
            timeout=timedelta(minutes=5),
            beat=timedelta(seconds=10),
        )


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_arming_sets_faulthandler_s_timer_to_exit_once_the_timeout_passes() -> None:
    timer = _FaulthandlerTimer(running_virtual_loop())

    with timer.exit_timer().exit_if_the_loop_freezes():
        calls = list(timer.calls)

    assert calls == ["at 0 s: set to 300 s, exit True"]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_each_beat_of_the_loop_sets_the_timer_again() -> None:
    loop = running_virtual_loop()
    timer, clock = _FaulthandlerTimer(loop), FakeLoopMonotonicClock(loop)

    with timer.exit_timer().exit_if_the_loop_freezes():
        await clock.sleep(timedelta(seconds=25))
        calls = list(timer.calls)

    assert calls == [
        "at 0 s: set to 300 s, exit True",
        "at 10 s: set to 300 s, exit True",
        "at 20 s: set to 300 s, exit True",
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_disarming_cancels_the_timer_and_the_beats() -> None:
    loop = running_virtual_loop()
    timer, clock = _FaulthandlerTimer(loop), FakeLoopMonotonicClock(loop)

    with timer.exit_timer().exit_if_the_loop_freezes():
        await clock.sleep(timedelta(seconds=15))
    await clock.sleep(timedelta(seconds=30))

    assert timer.calls == [
        "at 0 s: set to 300 s, exit True",
        "at 10 s: set to 300 s, exit True",
        "at 15 s: cancelled",
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_raise_out_of_the_context_disarms_too() -> None:
    loop = running_virtual_loop()
    timer, clock = _FaulthandlerTimer(loop), FakeLoopMonotonicClock(loop)

    with pytest.raises(KeyError), timer.exit_timer().exit_if_the_loop_freezes():
        await clock.sleep(timedelta(seconds=5))
        raise KeyError("results")
    await clock.sleep(timedelta(seconds=30))

    assert timer.calls == ["at 0 s: set to 300 s, exit True", "at 5 s: cancelled"]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_exit_after_a_delay_sets_the_timer_to_it() -> None:
    timer = _FaulthandlerTimer(running_virtual_loop())

    timer.exit_timer().exit_after(timedelta(seconds=15))

    assert timer.calls == ["at 0 s: set to 15 s, exit True"]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_once_an_exit_is_set_the_beats_no_longer_set_the_timer() -> None:
    loop = running_virtual_loop()
    timer, clock = _FaulthandlerTimer(loop), FakeLoopMonotonicClock(loop)
    exit_timer = timer.exit_timer()

    with exit_timer.exit_if_the_loop_freezes():
        await clock.sleep(timedelta(seconds=5))
        exit_timer.exit_after(timedelta(seconds=15))
        await clock.sleep(timedelta(seconds=25))
        calls = list(timer.calls)

    assert calls == ["at 0 s: set to 300 s, exit True", "at 5 s: set to 15 s, exit True"]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_first_exit_set_wins() -> None:
    loop = running_virtual_loop()
    timer, clock = _FaulthandlerTimer(loop), FakeLoopMonotonicClock(loop)
    exit_timer = timer.exit_timer()

    exit_timer.exit_after(timedelta(seconds=15))
    await clock.sleep(timedelta(seconds=5))
    exit_timer.exit_after(timedelta(seconds=10))

    assert timer.calls == ["at 0 s: set to 15 s, exit True"]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_exit_set_while_a_beat_sets_the_timer_is_set_again_last() -> None:
    timer = _FaulthandlerTimer(running_virtual_loop())
    exit_timer = timer.exit_timer()

    timer.interleaved = lambda: exit_timer.exit_after(timedelta(seconds=15))
    with exit_timer.exit_if_the_loop_freezes():
        pass

    assert timer.calls == [
        "at 0 s: set to 15 s, exit True",
        "at 0 s: set to 300 s, exit True",
        "at 0 s: set to 15 s, exit True",
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_exit_set_while_the_context_s_exit_cancels_the_timer_is_set_again() -> None:
    timer = _FaulthandlerTimer(running_virtual_loop())
    exit_timer = timer.exit_timer()

    with exit_timer.exit_if_the_loop_freezes():
        timer.interleaved = lambda: exit_timer.exit_after(timedelta(seconds=15))

    assert timer.calls == [
        "at 0 s: set to 300 s, exit True",
        "at 0 s: set to 15 s, exit True",
        "at 0 s: cancelled",
        "at 0 s: set to 15 s, exit True",
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_once_an_exit_is_set_the_context_s_exit_leaves_the_timer() -> None:
    timer = _FaulthandlerTimer(running_virtual_loop())
    exit_timer = timer.exit_timer()

    with exit_timer.exit_if_the_loop_freezes():
        exit_timer.exit_after(timedelta(seconds=15))

    assert timer.calls == ["at 0 s: set to 300 s, exit True", "at 0 s: set to 15 s, exit True"]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_timer_writes_the_stacks_to_fd_2() -> None:
    timer = _FaulthandlerTimer(running_virtual_loop())
    exit_timer = timer.exit_timer()

    with exit_timer.exit_if_the_loop_freezes():
        exit_timer.exit_after(timedelta(seconds=15))

    assert timer.files == [2, 2]


def _real_watchdog(timeout: timedelta) -> FaulthandlerExitTimer:
    return FaulthandlerExitTimer(
        dump_traceback_later=faulthandler.dump_traceback_later,
        cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
        monotonic_clock=AsyncioMonotonicClock(),
        timeout=timeout,
        beat=timeout / 10,
    )


async def _freezing_the_loop() -> None:
    with _real_watchdog(_TIMEOUT).exit_if_the_loop_freezes():
        threading.Event().wait(10 * _TIMEOUT.total_seconds())


def freeze_the_loop() -> None:
    """Arms the watchdog, then holds the loop for 10 timeouts on an event never set."""
    asyncio.run(_freezing_the_loop())


async def _turning_the_loop() -> None:
    with _real_watchdog(_TURNING_TIMEOUT).exit_if_the_loop_freezes():
        await AsyncioMonotonicClock().sleep(2 * _TURNING_TIMEOUT)


def turn_the_loop_past_the_timeout() -> None:
    """Arms the watchdog, then sleeps on the loop for 2 timeouts."""
    asyncio.run(_turning_the_loop())


async def _freezing_the_loop_once_disarmed() -> None:
    with _real_watchdog(_TIMEOUT).exit_if_the_loop_freezes():
        pass
    threading.Event().wait(2 * _TIMEOUT.total_seconds())


def freeze_the_loop_once_disarmed() -> None:
    """Arms then disarms the watchdog, then holds the loop for 2 timeouts."""
    asyncio.run(_freezing_the_loop_once_disarmed())


def test_a_frozen_loop_exits_1_past_the_timeout_with_every_thread_s_stack() -> None:
    child = run_in_a_child(freeze_the_loop)

    assert child.returncode == 1, child.stderr
    assert re.match(
        r"Timeout \(0:00:00\.500000\)!\nThread 0x[0-9a-f]+ \(most recent call first\):\n",
        child.stderr,
    ), child.stderr
    assert " in _freezing_the_loop\n" in child.stderr


def test_a_loop_turning_past_the_timeout_runs_on() -> None:
    child = run_in_a_child(turn_the_loop_past_the_timeout)

    assert (child.returncode, child.stderr) == (0, "")


def test_a_loop_frozen_once_disarmed_runs_on() -> None:
    child = run_in_a_child(freeze_the_loop_once_disarmed)

    assert (child.returncode, child.stderr) == (0, "")
