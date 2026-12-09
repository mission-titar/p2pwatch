"""The promise of the ``ShutdownRequestReader`` and ``ShutdownRequestWriter`` pair.

A change is read after one ``asyncio.sleep(0)``: the port lets it follow the call, on the loop's
next tick.
"""

import asyncio
from abc import ABC, abstractmethod

import pytest

from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.application.ports.driven.shutdown_request_writer import ShutdownRequestWriter


class ShutdownRequestStoreContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def writer(self) -> ShutdownRequestWriter:
        """The writer of a shutdown request no call has made yet."""

    @pytest.fixture
    @abstractmethod
    def reader(self) -> ShutdownRequestReader:
        """The reader of the writer's shutdown request."""

    async def test_the_crawler_starts_without_a_shutdown_request(
        self, reader: ShutdownRequestReader
    ) -> None:
        assert reader.is_shutdown_requested() is False

    async def test_a_shutdown_request_is_read(
        self, *, writer: ShutdownRequestWriter, reader: ShutdownRequestReader
    ) -> None:
        writer.set_shutdown_requested()
        await asyncio.sleep(0)  # noqa: TID251
        assert reader.is_shutdown_requested() is True

    async def test_a_change_from_another_thread_is_read_from_another_thread(
        self, *, writer: ShutdownRequestWriter, reader: ShutdownRequestReader
    ) -> None:
        await asyncio.to_thread(writer.set_shutdown_requested)
        await asyncio.sleep(0)  # noqa: TID251
        assert await asyncio.to_thread(reader.is_shutdown_requested) is True

    async def test_waiting_until_shutdown_requested_returns_at_once_when_requested(
        self, *, writer: ShutdownRequestWriter, reader: ShutdownRequestReader
    ) -> None:
        writer.set_shutdown_requested()
        await asyncio.sleep(0)  # noqa: TID251
        waiting = asyncio.create_task(reader.wait_until_shutdown_requested())
        await asyncio.sleep(0)  # noqa: TID251
        assert waiting.done()

    async def test_waiting_until_shutdown_requested_returns_once_it_is_requested(
        self, *, writer: ShutdownRequestWriter, reader: ShutdownRequestReader
    ) -> None:
        waiting = asyncio.create_task(reader.wait_until_shutdown_requested())
        await asyncio.sleep(0)  # noqa: TID251
        assert not waiting.done()
        writer.set_shutdown_requested()
        await asyncio.wait_for(waiting, 1.0)
