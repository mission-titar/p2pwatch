"""Tests for ``AsyncioShutdownRequestStore``, the shutdown request a signal's handler or the webui's
thread makes."""

import asyncio

import pytest

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from tests.contracts.application.ports.driven.shutdown_request_store_contract import (
    ShutdownRequestStoreContract,
)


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


@pytest.mark.asyncio
async def test_a_request_from_another_thread_wakes_the_wait() -> None:
    shutdown_request = AsyncioShutdownRequestStore()
    waiting = asyncio.create_task(shutdown_request.wait_until_shutdown_requested())
    await asyncio.sleep(0)  # noqa: TID251

    await asyncio.to_thread(shutdown_request.set_shutdown_requested)

    await asyncio.wait_for(waiting, 1.0)
