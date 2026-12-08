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


class DumpTracebackLater(Protocol):
    def __call__(self, timeout: float, *, exit: bool) -> None: ...


class CancelDumpTracebackLater(Protocol):
    def __call__(self) -> None: ...


class _PushBack(Protocol):
    def __call__(self) -> None: ...


@dataclass(kw_only=True)
class _Beat:
    """One beat of the loop: ``push_back``, then the next beat a ``period`` later on ``loop``."""

    loop: asyncio.AbstractEventLoop
    period: timedelta
    push_back: _PushBack
    next_beat: asyncio.TimerHandle = field(init=False)

    def __call__(self) -> None:
        self.push_back()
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
        self._dump_traceback_later = dump_traceback_later
        self._cancel_dump_traceback_later = cancel_dump_traceback_later
        self._monotonic_clock = monotonic_clock
        self._timeout = timeout
        self._beat = beat
        self._exit_end: MonotonicInstant | None = None

    @contextmanager
    def exit_if_the_loop_freezes(self) -> Iterator[None]:
        beat = _Beat(loop=asyncio.get_running_loop(), period=self._beat, push_back=self._push_back)
        beat()
        try:
            yield
        finally:
            beat.next_beat.cancel()
            if self._exit_end is None:
                self._cancel_dump_traceback_later()
                self._set_again_an_exit_set_meanwhile()

    def exit_after(self, delay: timedelta) -> None:
        """Exits the process with every thread's stack once ``delay`` has passed since the first
        call, whatever holds it: a later call, the loop's beats and its context's exit no longer
        move the timer, which only the process's end cancels."""
        if self._exit_end is not None:
            return
        self._exit_end = self._monotonic_clock.now() + delay
        self._dump_traceback_later(delay.total_seconds(), exit=True)

    def _push_back(self) -> None:
        if self._exit_end is None:
            self._dump_traceback_later(self._timeout.total_seconds(), exit=True)
            self._set_again_an_exit_set_meanwhile()

    def _set_again_an_exit_set_meanwhile(self) -> None:
        """Lock-free, so a signal's handler interrupting a beat never waits: an ``exit_after``
        from it or another thread, between the read and the timer's change, is set again."""
        exit_end = self._exit_end
        if exit_end is not None:
            remaining = exit_end - self._monotonic_clock.now()
            self._dump_traceback_later(remaining.total_seconds(), exit=True)
