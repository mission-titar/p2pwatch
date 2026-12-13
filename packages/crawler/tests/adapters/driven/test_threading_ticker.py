import threading
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.threading_ticker import ThreadingTicker
from p2pwatch.application.ports.driven.ticker import Ticker
from tests.contracts.application.ports.driven.ticker_contract import TickerContract
from tests.fakes.adapters.driven.fake_progress_line import FakeProgressLine


class TestThreadingTicker(TickerContract):
    @pytest.fixture
    def ticker(self) -> ThreadingTicker:
        return ThreadingTicker(AsyncioMonotonicClock())

    def let_periods_pass(self, ticker: Ticker, *, periods: int) -> None:
        """Its time passes alone."""


def test_a_tick_runs_on_another_thread_than_the_block() -> None:
    progress_line = FakeProgressLine()

    with ThreadingTicker(AsyncioMonotonicClock()).ticking(
        progress_line, period=timedelta(milliseconds=10)
    ):
        assert progress_line.wait_for(1)

    assert threading.get_ident() not in progress_line.threads
