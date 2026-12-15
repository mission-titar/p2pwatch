"""The promise of the ``DownloadActionReader`` and ``DownloadActionWriter`` pair.

An action is read pending from its record until it is taken; a wait returns at once if an action was
recorded since the previous one returned, however many were.
"""

import asyncio
from abc import ABC, abstractmethod
from random import Random

import pytest

from p2pwatch.application.ports.driven.download_action_reader import DownloadActionReader
from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from tests.support.domain.observation import draw_file
from tests.support.wait_on_another_thread import suspended_on_another_thread


def _draw_retry(randomness: Random) -> DownloadAction:
    return DownloadAction(file_id=draw_file(randomness).file_id, kind=DownloadActionKind.RETRY)


async def _a_few_loop_turns() -> None:
    """Far more turns than a wait takes to return on its event once set."""
    for _ in range(5):
        await asyncio.sleep(0)  # noqa: TID251


class DownloadActionStoreContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def writer(self) -> DownloadActionWriter:
        """The writer of a store no action was recorded in yet."""

    @pytest.fixture
    @abstractmethod
    def reader(self) -> DownloadActionReader:
        """The reader of the writer's store."""

    async def test_no_action_is_pending_at_first(self, reader: DownloadActionReader) -> None:
        assert reader.read_pending_actions() == ()

    async def test_each_action_recorded_is_read_pending_the_oldest_first(
        self, *, randomness: Random, writer: DownloadActionWriter, reader: DownloadActionReader
    ) -> None:
        first, second = _draw_retry(randomness), _draw_retry(randomness)
        writer.record_action(first)
        writer.record_action(second)
        assert reader.read_pending_actions() == (first, second)

    async def test_an_action_taken_is_no_longer_read_pending(
        self, *, randomness: Random, writer: DownloadActionWriter, reader: DownloadActionReader
    ) -> None:
        taken, left = _draw_retry(randomness), _draw_retry(randomness)
        writer.record_action(taken)
        writer.record_action(left)
        writer.set_action_taken(taken)
        assert reader.read_pending_actions() == (left,)

    async def test_an_action_recorded_from_another_thread_ends_the_wait_and_is_read(
        self, *, randomness: Random, writer: DownloadActionWriter, reader: DownloadActionReader
    ) -> None:
        action = _draw_retry(randomness)
        waiting = suspended_on_another_thread(reader.wait_until_action_recorded())
        writer.record_action(action)
        waiting.join(1.0)
        assert (waiting.is_alive(), reader.read_pending_actions()) == (False, (action,))

    async def test_an_action_recorded_before_any_wait_ends_the_first_at_once(
        self, *, randomness: Random, writer: DownloadActionWriter, reader: DownloadActionReader
    ) -> None:
        writer.record_action(_draw_retry(randomness))
        waiting = asyncio.create_task(reader.wait_until_action_recorded())
        await asyncio.sleep(0)  # noqa: TID251
        assert waiting.done()

    async def test_an_action_still_pending_ends_no_wait_after_the_one_its_record_ended(
        self, *, randomness: Random, writer: DownloadActionWriter, reader: DownloadActionReader
    ) -> None:
        waiting = asyncio.create_task(reader.wait_until_action_recorded())
        await _a_few_loop_turns()
        writer.record_action(_draw_retry(randomness))
        await asyncio.wait_for(waiting, 1.0)
        waiting_again = asyncio.create_task(reader.wait_until_action_recorded())
        await _a_few_loop_turns()
        assert not waiting_again.done()
        waiting_again.cancel()

    async def test_an_action_recorded_between_two_waits_ends_the_second_at_once(
        self, *, randomness: Random, writer: DownloadActionWriter, reader: DownloadActionReader
    ) -> None:
        writer.record_action(_draw_retry(randomness))
        await asyncio.wait_for(reader.wait_until_action_recorded(), 1.0)
        writer.record_action(_draw_retry(randomness))
        waiting = asyncio.create_task(reader.wait_until_action_recorded())
        await asyncio.sleep(0)  # noqa: TID251
        assert waiting.done()
