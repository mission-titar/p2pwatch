"""``FaulthandlerExitTimer``: ``LoopWatchdog`` and the last-resort exit over ``faulthandler``'s
timer, which writes every thread's stack then exits 1 from a thread of its own."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol

from p2pwatch.application.ports.driven.last_resort_exit import LastResortExit
from p2pwatch.application.ports.driven.loop_watchdog import LoopWatchdog
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.domain.monotonic_instant import MonotonicInstant

# fd 2, as the stop's lines: a signal's handler arms it, whatever sys.stderr is.
_STDERR_FILENO = 2


class DumpTracebackLater(Protocol):
    def __call__(self, timeout: float, *, exit: bool, file: int) -> None: ...


class CancelDumpTracebackLater(Protocol):
    def __call__(self) -> None: ...


class _FaulthandlerTimer:
    """``faulthandler``'s one timer, pushed back to ``timeout`` from now until an exit is set,
    which only the process's end cancels."""

    def __init__(
        self,
        *,
        dump_traceback_later: DumpTracebackLater,
        cancel_dump_traceback_later: CancelDumpTracebackLater,
        monotonic_clock: MonotonicClock,
        timeout: timedelta,
    ) -> None:
        self._dump_traceback_later = dump_traceback_later
        self._cancel_dump_traceback_later = cancel_dump_traceback_later
        self._monotonic_clock = monotonic_clock
        self._timeout = timeout
        self._exit_end: MonotonicInstant | None = None

    def exit_after(self, delay: timedelta) -> None:
        if self._exit_end is not None:
            return
        self._exit_end = self._monotonic_clock.now() + delay
        self._exit_in(delay)

    def push_back(self) -> None:
        if self._exit_end is None:
            self._exit_in(self._timeout)
            self._set_again_an_exit_set_meanwhile()

    def cancel(self) -> None:
        """Cancels the timer, unless an exit is set."""
        if self._exit_end is None:
            self._cancel_dump_traceback_later()
            self._set_again_an_exit_set_meanwhile()

    def _set_again_an_exit_set_meanwhile(self) -> None:
        """Lock-free, so a signal's handler interrupting a beat never waits: an ``exit_after``
        from it or another thread, between the read and the timer's change, is set again."""
        exit_end = self._exit_end
        if exit_end is not None:
            remaining = exit_end - self._monotonic_clock.now()
            self._exit_in(remaining)

    def _exit_in(self, delay: timedelta) -> None:
        self._dump_traceback_later(delay.total_seconds(), exit=True, file=_STDERR_FILENO)


@dataclass(kw_only=True)
class _Beat:
    """One beat of the loop: ``timer`` pushed back, then the next beat a ``period`` later on
    ``loop``."""

    loop: asyncio.AbstractEventLoop
    period: timedelta
    timer: _FaulthandlerTimer
    next_beat: asyncio.TimerHandle = field(init=False)

    def __call__(self) -> None:
        self.timer.push_back()
        self.next_beat = self.loop.call_later(self.period.total_seconds(), self)


class FaulthandlerExitTimer(LoopWatchdog, LastResortExit):
    """Exits with every thread's stack once the loop has not turned for ``timeout``, each ``beat``
    pushing ``faulthandler``'s one timer back, or once ``exit_after``'s delay has passed."""

    def __init__(
        self,
        *,
        dump_traceback_later: DumpTracebackLater,
        cancel_dump_traceback_later: CancelDumpTracebackLater,
        monotonic_clock: MonotonicClock,
        timeout: timedelta,
        beat: timedelta,
    ) -> None:
        self._timer = _FaulthandlerTimer(
            dump_traceback_later=dump_traceback_later,
            cancel_dump_traceback_later=cancel_dump_traceback_later,
            monotonic_clock=monotonic_clock,
            timeout=timeout,
        )
        self._beat = beat

    @contextmanager
    def exit_if_the_loop_freezes(self) -> Iterator[None]:
        beat = _Beat(loop=asyncio.get_running_loop(), period=self._beat, timer=self._timer)
        beat()
        try:
            yield
        finally:
            beat.next_beat.cancel()
            self._timer.cancel()

    def exit_after(self, delay: timedelta) -> None:
        """Exits the process with every thread's stack once ``delay`` has passed since the first
        call, whatever holds it: a later call, the loop's beats and its context's exit no longer
        move the timer, which only the process's end cancels."""
        self._timer.exit_after(delay)
