"""An event loop whose clock is virtual: whenever every task waits, it jumps to the next timer
instead of sleeping, so concurrent tasks share one simulated time."""

import asyncio
import selectors
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Protocol

import pytest

from p2pwatch.domain.monotonic_instant import MonotonicInstant

# The instants the loop's time zero reads on each clock.
EPOCH = datetime(2026, 10, 9, tzinfo=UTC)
MONOTONIC_EPOCH = MonotonicInstant(nanoseconds=0)


class _VirtualSelector(selectors.DefaultSelector):
    """Never blocks: the wait the loop asks for advances the virtual time instead."""

    def __init__(self) -> None:
        super().__init__()
        self.time = 0.0

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        assert not super().select(0), "I/O is ready, which a virtual wait would skip past"
        assert timeout is not None, "every task waits and no timer is set: a deadlock"
        self.time += timeout
        return []


class VirtualLoop(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        self._virtual = _VirtualSelector()
        super().__init__(self._virtual)

    def time(self) -> float:
        return self._virtual.time


@pytest.fixture
def virtual_loop() -> Iterator[VirtualLoop]:
    """A loop a harness builds its objects on, then steps with ``run_until_complete``; a test that
    is a coroutine is marked ``virtual_time`` instead, and reads ``running_virtual_loop()``."""
    loop = VirtualLoop()
    yield loop
    loop.close()


class _LoopFactory(Protocol):
    def __call__(self) -> asyncio.AbstractEventLoop: ...


def pytest_asyncio_loop_factories(item: pytest.Function) -> Mapping[str, _LoopFactory]:
    """A test marked ``virtual_time`` runs on a ``VirtualLoop``, any other on asyncio's own; the
    ``virtual_loop`` fixture would build a second loop, which the test's code would not run on."""
    if item.get_closest_marker("virtual_time") is None:
        return {"default": asyncio.new_event_loop}
    if "virtual_loop" in item.fixturenames:
        pytest.fail(
            f"{item.nodeid} requests virtual_loop: a test marked virtual_time reads its loop with "
            "running_virtual_loop()",
            pytrace=False,
        )
    return {"virtual": VirtualLoop}


def running_virtual_loop() -> VirtualLoop:
    """The test's running loop, virtual once the test is marked ``virtual_time``."""
    loop = asyncio.get_running_loop()
    if not isinstance(loop, VirtualLoop):
        msg = "the test runs on asyncio's own loop: mark it virtual_time"
        raise RuntimeError(msg)
    return loop
