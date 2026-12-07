"""``AsyncioShutdownDeadline``: armed at the request, it fires as the deadline, and only it."""

import asyncio
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_run_state_store import AsyncioRunStateStore
from p2pwatch.adapters.driven.asyncio_shutdown_deadline import AsyncioShutdownDeadline
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError

# Far beyond the deadline's own: only a deadline that never fires reaches it.
_WAIT_SECONDS = 5.0


@pytest.mark.asyncio
async def test_a_timeout_error_of_its_body_passes_through_as_it_is() -> None:
    run_state = AsyncioRunStateStore(loop=asyncio.get_running_loop())

    with pytest.raises(TimeoutError, match="an amuleapi bug"):
        async with AsyncioShutdownDeadline(
            deadline_seconds=_WAIT_SECONDS, run_state_reader=run_state
        ):
            raise TimeoutError("an amuleapi bug")


@pytest.mark.asyncio
async def test_its_deadline_armed_at_the_request_cuts_the_body() -> None:
    run_state = AsyncioRunStateStore(loop=asyncio.get_running_loop())

    with pytest.raises(ShutdownDeadlineError, match=r"cut after 0\.01 s"):
        async with AsyncioShutdownDeadline(deadline_seconds=0.01, run_state_reader=run_state):
            run_state.set_shutdown_requested()
            await AsyncioMonotonicClock().sleep(timedelta(seconds=_WAIT_SECONDS))


@pytest.mark.asyncio
async def test_a_timeout_error_its_body_raises_once_cut_ends_as_the_deadline() -> None:
    run_state = AsyncioRunStateStore(loop=asyncio.get_running_loop())

    with pytest.raises(ShutdownDeadlineError, match=r"cut after 0\.01 s"):
        async with AsyncioShutdownDeadline(deadline_seconds=0.01, run_state_reader=run_state):
            run_state.set_shutdown_requested()
            try:
                await AsyncioMonotonicClock().sleep(timedelta(seconds=_WAIT_SECONDS))
            except asyncio.CancelledError as cut:
                raise TimeoutError("a close's own timeout") from cut
