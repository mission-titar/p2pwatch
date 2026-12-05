"""The composition's shutdown bound: armed, its firing is the shutdown deadline, and only it; the
close runs within it once its body has ended."""

import asyncio

import pytest

from p2pwatch.composition.crawler_composition import shutdown_bound
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError

# Far beyond the bound's own deadline: only a bound that never fires reaches it.
_WAIT_SECONDS = 5.0


class _Close:
    """Notes when it starts, then ends at once, or never once told to hang."""

    def __init__(self, *, hangs: bool = False) -> None:
        self.started = 0
        self._hangs = hangs

    async def __call__(self) -> None:
        self.started += 1
        if self._hangs:
            await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_a_timeout_error_of_its_body_passes_through_as_it_is() -> None:
    with pytest.raises(TimeoutError, match="an amuleapi bug"):
        async with shutdown_bound(deadline_seconds=_WAIT_SECONDS, close=_Close()):
            raise TimeoutError("an amuleapi bug")


@pytest.mark.asyncio
async def test_once_armed_its_deadline_cuts_the_body_as_a_shutdown_deadline_error() -> None:
    close = _Close()
    async with asyncio.timeout(_WAIT_SECONDS):
        with pytest.raises(ShutdownDeadlineError, match=r"cut after 0\.01 s"):
            async with shutdown_bound(deadline_seconds=0.01, close=close) as arm_shutdown_bound:
                arm_shutdown_bound()
                await asyncio.Event().wait()

    # What is left is the resource stack's to close, within its own bound.
    assert close.started == 0


@pytest.mark.asyncio
async def test_its_close_runs_within_it_once_its_body_has_ended() -> None:
    close = _Close()

    async with shutdown_bound(deadline_seconds=_WAIT_SECONDS, close=close):
        pass

    assert close.started == 1


@pytest.mark.asyncio
async def test_once_armed_its_deadline_cuts_the_close_as_a_shutdown_deadline_error() -> None:
    close = _Close(hangs=True)

    async with asyncio.timeout(_WAIT_SECONDS):
        with pytest.raises(ShutdownDeadlineError, match=r"cut after 0\.01 s"):
            async with shutdown_bound(deadline_seconds=0.01, close=close) as arm_shutdown_bound:
                arm_shutdown_bound()

    assert close.started == 1
