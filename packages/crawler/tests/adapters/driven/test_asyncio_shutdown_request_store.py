"""Tests for ``AsyncioShutdownRequestStore``, the shutdown request a signal's handler or the webui's
thread makes."""

import asyncio
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from types import CodeType

import pytest

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from tests.contracts.application.ports.driven.shutdown_request_store_contract import (
    ShutdownRequestStoreContract,
)
from tests.support.wait_on_another_thread import suspended_on_another_thread


class TestAsyncioShutdownRequestStore(ShutdownRequestStoreContract):
    @pytest.fixture
    def shutdown_request_store(self) -> AsyncioShutdownRequestStore:
        return AsyncioShutdownRequestStore()

    @pytest.fixture
    def writer(
        self, shutdown_request_store: AsyncioShutdownRequestStore
    ) -> AsyncioShutdownRequestStore:
        return shutdown_request_store

    @pytest.fixture
    def reader(
        self, shutdown_request_store: AsyncioShutdownRequestStore
    ) -> AsyncioShutdownRequestStore:
        return shutdown_request_store


def test_a_request_from_another_thread_wakes_the_wait() -> None:
    shutdown_request = AsyncioShutdownRequestStore()
    waiting = suspended_on_another_thread(shutdown_request.wait_until_shutdown_requested())

    shutdown_request.set_shutdown_requested()

    waiting.join(1.0)
    assert not waiting.is_alive()


@dataclass(kw_only=True)
class _RequestAtALine:
    """Requests the shutdown as the wait reaches its ``line_event``-th line, as a signal's handler
    runs between two lines of the main thread."""

    shutdown_request: AsyncioShutdownRequestStore
    line_event: int
    reached: int = 0

    def __call__(self, code: CodeType, line_number: int) -> None:  # noqa: PLR0917
        self.reached += 1
        if self.reached == self.line_event:
            self.shutdown_request.set_shutdown_requested()


@contextmanager
def _each_line_of(code: CodeType, *, calling: _RequestAtALine) -> Iterator[None]:
    """Calls ``calling`` at each line ``code`` runs; ``sys.settrace`` would replace coverage's
    tracer."""
    tool, line = sys.monitoring.DEBUGGER_ID, sys.monitoring.events.LINE
    sys.monitoring.use_tool_id(tool, "a request between two lines")
    sys.monitoring.register_callback(tool, line, calling)
    sys.monitoring.set_local_events(tool, code, line)
    try:
        yield
    finally:
        sys.monitoring.set_local_events(tool, code, sys.monitoring.events.NO_EVENTS)
        sys.monitoring.register_callback(tool, line, None)
        sys.monitoring.free_tool_id(tool)


# The wait's lines up to its suspension: its loop kept, the request read, its event awaited.
@pytest.mark.parametrize("line_event", [1, 2, 3])
@pytest.mark.asyncio
async def test_a_request_between_two_lines_of_the_wait_s_start_wakes_it(line_event: int) -> None:
    shutdown_request = AsyncioShutdownRequestStore()
    request = _RequestAtALine(shutdown_request=shutdown_request, line_event=line_event)

    with _each_line_of(
        AsyncioShutdownRequestStore.wait_until_shutdown_requested.__code__, calling=request
    ):
        await asyncio.wait_for(shutdown_request.wait_until_shutdown_requested(), 1.0)
