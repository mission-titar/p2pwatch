"""``FaulthandlerLoopWatchdog``: ``LoopWatchdog`` over ``faulthandler``'s timer, which writes every
thread's stack then exits 1 from a thread of its own."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Protocol

from p2pwatch.application.ports.driven.loop_watchdog import LoopWatchdog


class DumpTracebackLater(Protocol):
    def __call__(self, timeout: float, *, exit: bool) -> None: ...


class CancelDumpTracebackLater(Protocol):
    def __call__(self) -> None: ...


class FaulthandlerLoopWatchdog(LoopWatchdog):
    """Exits the process with every thread's stack once the event loop has not turned for
    ``timeout``: each ``beat``, a callback on the loop pushes ``faulthandler``'s exit timer back."""

    def __init__(
        self,
        *,
        dump_traceback_later: DumpTracebackLater,
        cancel_dump_traceback_later: CancelDumpTracebackLater,
        timeout: timedelta,
        beat: timedelta,
    ) -> None:
        self._dump_traceback_later = dump_traceback_later
        self._cancel_dump_traceback_later = cancel_dump_traceback_later
        self._timeout = timeout
        self._beat = beat

    @contextmanager
    def exit_if_the_loop_freezes(self) -> Iterator[None]:
        loop = asyncio.get_running_loop()
        next_beat: asyncio.TimerHandle

        def beat() -> None:
            nonlocal next_beat
            self._dump_traceback_later(self._timeout.total_seconds(), exit=True)
            next_beat = loop.call_later(self._beat.total_seconds(), beat)

        beat()
        try:
            yield
        finally:
            next_beat.cancel()
            self._cancel_dump_traceback_later()
