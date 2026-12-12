from datetime import timedelta

import pytest

from p2pwatch_amule.application.ports.driven.monotonic_clock import MonotonicClock
from tests.contracts.application.ports.driven.monotonic_clock_contract import (
    MonotonicClockContract,
)
from tests.fakes.adapters.driven.fake_monotonic_clock import FakeMonotonicClock


class TestFakeMonotonicClock(MonotonicClockContract):
    @pytest.fixture
    def monotonic_clock(self) -> FakeMonotonicClock:
        return FakeMonotonicClock()

    def time_followed(self, monotonic_clock: MonotonicClock) -> timedelta:
        assert isinstance(monotonic_clock, FakeMonotonicClock)
        return sum(monotonic_clock.sleeps, timedelta())
