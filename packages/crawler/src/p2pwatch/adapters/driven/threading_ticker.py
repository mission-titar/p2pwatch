"""``ThreadingTicker``: ticks from a thread of its own, which SQLite lets run since it releases
the GIL while it works."""

import threading
from dataclasses import dataclass
from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.ticker import Operation, Tick, Ticker
from p2pwatch.domain.monotonic_instant import MonotonicInstant


class ThreadingTicker(Ticker):
    def __init__(self, monotonic_clock: MonotonicClock) -> None:
        self._monotonic_clock = monotonic_clock

    def run[T](self, operation: Operation[T], *, tick: Tick, period: timedelta) -> T:
        ended = threading.Event()
        ticking = threading.Thread(
            target=_TickingUntilEnded(
                ended=ended,
                tick=tick,
                period=period,
                monotonic_clock=self._monotonic_clock,
                began=self._monotonic_clock.now(),
            ),
            name="ticker",
            daemon=True,
        )
        ticking.start()
        try:
            return operation()
        finally:
            ended.set()
            ticking.join()


@dataclass(frozen=True, kw_only=True)
class _TickingUntilEnded:
    """The ticking thread's target: ``tick`` every ``period`` since ``began`` until ``ended``."""

    ended: threading.Event
    tick: Tick
    period: timedelta
    monotonic_clock: MonotonicClock
    began: MonotonicInstant

    def __call__(self) -> None:
        # Not MonotonicClock.sleep: it waits on the event loop the operation holds.
        while not self.ended.wait(self.period.total_seconds()):
            self.tick(elapsed=self.monotonic_clock.now() - self.began)
