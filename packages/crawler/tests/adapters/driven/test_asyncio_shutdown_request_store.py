"""Tests for ``AsyncioShutdownRequestStore``, the shutdown request the webui makes from its own
thread."""

import asyncio

import pytest
import pytest_asyncio

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from tests.contracts.application.ports.driven.shutdown_request_store_contract import (
    ShutdownRequestStoreContract,
)
from tests.fakes.adapters.driven.fake_recording_event_loop import FakeRecordingEventLoop


class TestAsyncioShutdownRequestStore(ShutdownRequestStoreContract):
    @pytest_asyncio.fixture
    async def shutdown_request_store(self) -> AsyncioShutdownRequestStore:
        return AsyncioShutdownRequestStore(loop=asyncio.get_running_loop())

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


def test_a_change_is_deferred_to_the_loop_thread_via_call_soon_threadsafe() -> None:
    """Nothing changes inline on the caller's thread: the change applies once the loop runs it."""
    loop = FakeRecordingEventLoop()
    shutdown_request = AsyncioShutdownRequestStore(
        loop=loop,  # type: ignore[arg-type]  # fake loop, only call_soon_threadsafe is used
    )
    shutdown_request.set_shutdown_requested()
    assert len(loop.callbacks) == 1
    assert not shutdown_request.is_shutdown_requested()
    loop.callbacks[0]()
    assert shutdown_request.is_shutdown_requested()
