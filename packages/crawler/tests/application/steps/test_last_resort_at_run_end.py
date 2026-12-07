"""``LastResortAtRunEnd``: the last resort armed with its delay once the run ends, never before."""

import asyncio
from datetime import timedelta

import pytest

from p2pwatch.application.steps.last_resort_at_run_end import LastResortAtRunEnd
from tests.fakes.adapters.driven.fake_last_resort_exit import FakeLastResortExit

_DELAY = timedelta(seconds=15)


def _recording(armings: list[timedelta]) -> FakeLastResortExit:
    return FakeLastResortExit(on_arming=lambda delay: armings.append(delay))


@pytest.mark.asyncio
async def test_a_run_ending_normally_arms_the_last_resort_with_its_delay() -> None:
    armings: list[timedelta] = []

    async with LastResortAtRunEnd(_recording(armings), delay=_DELAY):
        pass

    assert armings == [_DELAY]


@pytest.mark.asyncio
async def test_a_run_ending_on_an_error_arms_the_last_resort_and_lets_the_error_through() -> None:
    armings: list[timedelta] = []

    with pytest.raises(RuntimeError, match="a bug of the run"):
        async with LastResortAtRunEnd(_recording(armings), delay=_DELAY):
            raise RuntimeError("a bug of the run")

    assert armings == [_DELAY]


async def _run_until_cancelled(armings: list[timedelta], *, entered: asyncio.Event) -> None:
    async with LastResortAtRunEnd(_recording(armings), delay=_DELAY):
        entered.set()
        await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_a_cancelled_run_arms_the_last_resort() -> None:
    armings: list[timedelta] = []
    entered = asyncio.Event()
    run = asyncio.create_task(_run_until_cancelled(armings, entered=entered))
    await entered.wait()

    run.cancel()

    with pytest.raises(asyncio.CancelledError):
        await run
    assert armings == [_DELAY]


@pytest.mark.asyncio
async def test_the_last_resort_is_not_armed_before_the_run_ends() -> None:
    armings: list[timedelta] = []

    async with LastResortAtRunEnd(_recording(armings), delay=_DELAY):
        armings_during_the_run = list(armings)

    assert armings_during_the_run == []
