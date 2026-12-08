from dataclasses import dataclass
from datetime import timedelta

import pytest

from tests.contracts.application.ports.driven.monotonic_clock_contract import (
    Action,
    ElapsedDuring,
    MonotonicClockContract,
)
from tests.fakes.adapters.driven.fake_monotonic_clock import FakeMonotonicClock


@dataclass(frozen=True, kw_only=True)
class _ElapsedOnTheFakeClock:
    """The sum of the sleeps ``monotonic_clock`` recorded during an action."""

    monotonic_clock: FakeMonotonicClock

    def __call__(self, action: Action) -> timedelta:
        sleeps_before = len(self.monotonic_clock.sleeps)
        action()
        return sum(self.monotonic_clock.sleeps[sleeps_before:], timedelta())


class TestFakeMonotonicClock(MonotonicClockContract):
    @pytest.fixture
    def monotonic_clock(self) -> FakeMonotonicClock:
        return FakeMonotonicClock()

    @pytest.fixture
    def elapsed_during(self, monotonic_clock: FakeMonotonicClock) -> ElapsedDuring:
        return _ElapsedOnTheFakeClock(monotonic_clock=monotonic_clock)
