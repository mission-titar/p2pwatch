import time
from datetime import timedelta

import pytest

from p2pwatch_amule.adapters.driven.system_monotonic_clock import SystemMonotonicClock
from p2pwatch_amule.application.ports.driven.monotonic_clock import MonotonicClock
from tests.contracts.application.ports.driven.monotonic_clock_contract import (
    MonotonicClockContract,
)


class TestSystemMonotonicClock(MonotonicClockContract):
    @pytest.fixture
    def monotonic_clock(self) -> SystemMonotonicClock:
        return SystemMonotonicClock()

    def time_followed(self, monotonic_clock: MonotonicClock) -> timedelta:
        return timedelta(microseconds=time.monotonic_ns() / 1000)  # noqa: TID251
