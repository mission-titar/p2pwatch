"""The promise of the ``MonotonicClock`` port. A real clock sleeps for real: 10 ms per sleep."""

from abc import ABC, abstractmethod
from datetime import timedelta

import pytest

from p2pwatch_amule.application.ports.driven.monotonic_clock import MonotonicClock

_SLEEP = timedelta(milliseconds=10)


class MonotonicClockContract(ABC):
    @pytest.fixture
    @abstractmethod
    def monotonic_clock(self) -> MonotonicClock:
        """The clock under test."""

    @abstractmethod
    def time_followed(self, monotonic_clock: MonotonicClock) -> timedelta:
        """The time ``monotonic_clock`` follows, read now: the system's, or the fake's sleeps."""

    def test_a_sleep_returns_once_its_duration_has_passed_less_a_microsecond(
        self, monotonic_clock: MonotonicClock
    ) -> None:
        before = self.time_followed(monotonic_clock)

        monotonic_clock.sleep(_SLEEP)

        assert self.time_followed(monotonic_clock) - before >= _SLEEP - timedelta(microseconds=1)
