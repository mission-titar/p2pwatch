"""The promise of the ``Ticker`` port. A real ticker waits for real: 10 ms per period."""

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta

import pytest

from p2pwatch.application.ports.driven.ticker import Ticker
from tests.fakes.adapters.driven.fake_progress_line import FakeProgressLine

_PERIOD = timedelta(milliseconds=10)
_TIMEOUT = timedelta(seconds=5)


class TickerContract(ABC):
    @pytest.fixture
    @abstractmethod
    def ticker(self) -> Ticker:
        """A ticker no block has used yet."""

    @abstractmethod
    def let_periods_pass(self, ticker: Ticker, *, periods: int) -> None:
        """Lets ``periods`` periods pass for ``ticker``, from inside its block or after it,
        for a ticker whose time does not pass alone."""

    def test_ticking_raises_what_its_block_raises(self, ticker: Ticker) -> None:
        with (
            pytest.raises(ValueError, match="the block failed"),
            ticker.ticking(FakeProgressLine(), period=_PERIOD),
        ):
            raise ValueError("the block failed")

    def test_each_tick_comes_a_period_after_the_previous_while_the_block_runs(
        self, ticker: Ticker
    ) -> None:
        progress_line = FakeProgressLine()

        with ticker.ticking(progress_line, period=_PERIOD):
            self.let_periods_pass(ticker, periods=3)
            assert progress_line.wait_for(3)
        starts = [timedelta(0), *progress_line.elapsed[:-1]]
        less_a_microsecond = _PERIOD - timedelta(microseconds=1)
        assert all(
            elapsed - start >= less_a_microsecond
            for start, elapsed in zip(starts, progress_line.elapsed, strict=True)
        )

    def test_no_tick_comes_once_the_block_has_exited(self, ticker: Ticker) -> None:
        progress_line = FakeProgressLine()

        with ticker.ticking(progress_line, period=_PERIOD):
            self.let_periods_pass(ticker, periods=1)
            assert progress_line.wait_for(1)
        count = len(progress_line.elapsed)
        self.let_periods_pass(ticker, periods=1)
        assert not progress_line.wait_for(count + 1, timeout=10 * _PERIOD)

    def test_the_block_exits_without_waiting_for_its_period(self, ticker: Ticker) -> None:
        exited = threading.Event()

        threading.Thread(
            target=_HourLongPeriodBlock(ticker=ticker, exited=exited), daemon=True
        ).start()

        assert exited.wait(_TIMEOUT.total_seconds())


@dataclass(frozen=True, kw_only=True)
class _HourLongPeriodBlock:
    """Runs an empty block on ``ticker`` with an hour-long period, then sets ``exited``."""

    ticker: Ticker
    exited: threading.Event

    def __call__(self) -> None:
        with self.ticker.ticking(FakeProgressLine(), period=timedelta(hours=1)):
            pass
        self.exited.set()
