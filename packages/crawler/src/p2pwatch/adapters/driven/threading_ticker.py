"""``ThreadingTicker``: ticks from a thread of its own, which SQLite lets run since it releases
the GIL while it works."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.progress_line import ProgressLine
from p2pwatch.application.ports.driven.ticker import Ticker
from p2pwatch.domain.monotonic_instant import MonotonicInstant


class ThreadingTicker(Ticker):
    def __init__(self, monotonic_clock: MonotonicClock) -> None:
        self._monotonic_clock = monotonic_clock

    @contextmanager
    def ticking(self, progress_line: ProgressLine, *, period: timedelta) -> Iterator[None]:
        ended = threading.Event()
        thread = threading.Thread(
            target=_TickingUntilEnded(
                ended=ended,
                progress_line=progress_line,
                period=period,
                monotonic_clock=self._monotonic_clock,
                began=self._monotonic_clock.now(),
            ),
            name="ticker",
            daemon=True,
        )
        thread.start()
        try:
            yield
        finally:
            ended.set()
            thread.join()


@dataclass(frozen=True, kw_only=True)
class _TickingUntilEnded:
    """The ticking thread's target: reports ``progress_line`` every ``period`` since ``began``
    until ``ended``."""

    ended: threading.Event
    progress_line: ProgressLine
    period: timedelta
    monotonic_clock: MonotonicClock
    began: MonotonicInstant

    def __call__(self) -> None:
        # Not MonotonicClock.sleep: it waits on the event loop the block holds.
        while not self.ended.wait(self.period.total_seconds()):
            self.progress_line.report(elapsed=self.monotonic_clock.now() - self.began)
