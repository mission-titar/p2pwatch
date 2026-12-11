"""The promise of the ``PendingNotificationReader`` and ``PendingNotificationWriter`` pair."""

import asyncio
from abc import ABC, abstractmethod

import pytest

from p2pwatch.application.ports.driven.pending_notification_reader import (
    PendingNotificationReader,
)
from p2pwatch.application.ports.driven.pending_notification_writer import (
    PendingNotificationWriter,
)
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.notification import RelayedLogLine
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.notification_sends import PendingNotification
from p2pwatch.domain.observability.severity import Severity

_ONLINE = RelayedLogLine(message="🟢 node online", severity=Severity.INFO, node_id=NodeId("n1"))
_OFFLINE = RelayedLogLine(message="🔴 node offline", severity=Severity.INFO, node_id=NodeId("n1"))
_DISCORD = NotificationDestination(scheme="discord", audience=Audience.OPERATIONS)
_NTFY = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS)


def _taken(
    *,
    writer: PendingNotificationWriter,
    reader: PendingNotificationReader,
    destination: NotificationDestination,
) -> list[PendingNotification]:
    """Each notification pending for ``destination``, the oldest first, its send ended."""
    taken = []
    while (entry := reader.read_oldest(destination)) is not None:
        taken.append(entry)
        writer.set_send_ended(entry)
    return taken


class PendingNotificationStoreContract(ABC):
    pytestmark = pytest.mark.asyncio

    @pytest.fixture
    @abstractmethod
    def writer(self) -> PendingNotificationWriter:
        """The writer of a store just built."""

    @pytest.fixture
    @abstractmethod
    def reader(self) -> PendingNotificationReader:
        """The reader of the writer's store."""

    async def test_each_notification_is_left_for_each_destination_each_one_s_taken_oldest_first(
        self, *, writer: PendingNotificationWriter, reader: PendingNotificationReader
    ) -> None:
        writer.record_pending(_ONLINE, destinations=[_DISCORD, _NTFY])
        writer.record_pending(_OFFLINE, destinations=[_DISCORD])

        assert (
            _taken(writer=writer, reader=reader, destination=_DISCORD),
            _taken(writer=writer, reader=reader, destination=_NTFY),
        ) == (
            [
                PendingNotification(notification=_ONLINE, destination=_DISCORD),
                PendingNotification(notification=_OFFLINE, destination=_DISCORD),
            ],
            [PendingNotification(notification=_ONLINE, destination=_NTFY)],
        )

    async def test_the_wait_returns_once_a_notification_is_left(
        self, *, writer: PendingNotificationWriter, reader: PendingNotificationReader
    ) -> None:
        waiting = asyncio.create_task(reader.wait_until_pending(_DISCORD))
        for _ in range(3):
            await asyncio.sleep(0)  # noqa: TID251
        waited_while_empty = not waiting.done()

        writer.record_pending(_ONLINE, destinations=[_DISCORD])
        await asyncio.wait_for(waiting, 1.0)

        assert waited_while_empty

    async def test_the_wait_for_a_destination_keeps_waiting_while_only_another_s_entries_are_left(
        self, *, writer: PendingNotificationWriter, reader: PendingNotificationReader
    ) -> None:
        waiting = asyncio.create_task(reader.wait_until_pending(_DISCORD))

        writer.record_pending(_ONLINE, destinations=[_NTFY])
        for _ in range(3):
            await asyncio.sleep(0)  # noqa: TID251

        assert not waiting.done()
        waiting.cancel()

    async def test_the_wait_returns_at_once_while_it_holds_an_entry(
        self, *, writer: PendingNotificationWriter, reader: PendingNotificationReader
    ) -> None:
        writer.record_pending(_ONLINE, destinations=[_DISCORD])
        await reader.wait_until_pending(_DISCORD)

        waiting = asyncio.create_task(reader.wait_until_pending(_DISCORD))
        for _ in range(3):
            await asyncio.sleep(0)  # noqa: TID251

        assert waiting.done()

    async def test_a_wake_with_nothing_left_since_the_entries_were_sent_keeps_waiting(
        self, *, writer: PendingNotificationWriter, reader: PendingNotificationReader
    ) -> None:
        writer.record_pending(_ONLINE, destinations=[_DISCORD])
        writer.set_send_ended(PendingNotification(notification=_ONLINE, destination=_DISCORD))
        waiting = asyncio.create_task(reader.wait_until_pending(_DISCORD))
        for _ in range(3):
            await asyncio.sleep(0)  # noqa: TID251

        assert not waiting.done()
        waiting.cancel()

    async def test_a_notification_for_no_destination_holds_no_entry(
        self, *, writer: PendingNotificationWriter, reader: PendingNotificationReader
    ) -> None:
        writer.record_pending(_ONLINE, destinations=[])

        assert (reader.read_oldest(_DISCORD), reader.read_oldest(_NTFY)) == (None, None)
