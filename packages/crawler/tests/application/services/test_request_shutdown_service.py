"""``RequestShutdownService``: arms the last resort, then requests the shutdown."""

from datetime import timedelta

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.application.services.request_shutdown_service import RequestShutdownService
from tests.fakes.adapters.driven.fake_last_resort_exit import FakeLastResortExit


def test_a_shutdown_request_arms_the_last_resort_before_it_is_recorded() -> None:
    shutdown_request = AsyncioShutdownRequestStore()
    armings: list[tuple[timedelta, bool]] = []
    last_resort_exit = FakeLastResortExit(
        on_arming=lambda delay: armings.append((delay, shutdown_request.is_shutdown_requested()))
    )

    RequestShutdownService(
        shutdown_request, last_resort_exit=last_resort_exit, last_resort_delay=timedelta(seconds=15)
    ).request_shutdown()

    assert (armings, shutdown_request.is_shutdown_requested()) == (
        [(timedelta(seconds=15), False)],
        True,
    )
