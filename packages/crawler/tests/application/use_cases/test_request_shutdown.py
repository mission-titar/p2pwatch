"""``RequestShutdown``: arms the last resort, then requests the run state's shutdown."""

from datetime import timedelta

from p2pwatch.application.use_cases.request_shutdown import RequestShutdown
from tests.fakes.adapters.driven.fake_last_resort_exit import FakeLastResortExit
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore


def test_a_shutdown_request_arms_the_last_resort_before_it_reaches_the_run_state() -> None:
    run_state = FakeRunStateStore()
    armings: list[tuple[timedelta, bool]] = []
    last_resort_exit = FakeLastResortExit(
        on_arming=lambda delay: armings.append((delay, run_state.is_shutdown_requested()))
    )

    RequestShutdown(
        run_state, last_resort_exit=last_resort_exit, last_resort_delay=timedelta(seconds=15)
    ).request_shutdown()

    assert (armings, run_state.is_shutdown_requested()) == ([(timedelta(seconds=15), False)], True)
