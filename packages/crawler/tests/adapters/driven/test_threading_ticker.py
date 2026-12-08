import threading
from dataclasses import dataclass
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.threading_ticker import ThreadingTicker
from p2pwatch.application.ports.driven.ticker import Ticker
from tests.contracts.application.ports.driven.ticker_contract import TickerContract


class TestThreadingTicker(TickerContract):
    @pytest.fixture
    def ticker(self) -> ThreadingTicker:
        return ThreadingTicker(AsyncioMonotonicClock())

    def let_periods_pass(self, ticker: Ticker, *, periods: int) -> None:
        """Its time passes alone."""


@dataclass(frozen=True, kw_only=True)
class _TickRecordingItsThread:
    """Keeps in ``threads`` the thread each tick runs on, then sets ``ticked``."""

    threads: list[int]
    ticked: threading.Event

    def __call__(self, *, elapsed: timedelta) -> None:
        self.threads.append(threading.get_ident())
        self.ticked.set()


def test_a_tick_runs_on_another_thread_than_the_operation() -> None:
    threads: list[int] = []
    ticked = threading.Event()
    tick = _TickRecordingItsThread(threads=threads, ticked=ticked)

    ThreadingTicker(AsyncioMonotonicClock()).run(
        lambda: ticked.wait(5.0), tick=tick, period=timedelta(milliseconds=10)
    )

    assert threads
    assert threading.get_ident() not in threads
