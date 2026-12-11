"""``AsyncioPendingNotificationStore``: the outbox, the notifications left to send, such as a tier
rise for the community's Discord webhook, in memory only: those left at an abrupt stop are lost."""

import asyncio
from collections.abc import Sequence

from p2pwatch.application.ports.driven.pending_notification_reader import (
    PendingNotificationReader,
)
from p2pwatch.application.ports.driven.pending_notification_writer import (
    PendingNotificationWriter,
)
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from p2pwatch.domain.observability.notification_sends import PendingNotification


class AsyncioPendingNotificationStore(PendingNotificationWriter, PendingNotificationReader):
    """One entry per notification and destination, the oldest first, and an ``asyncio.Event`` per
    destination, set by each record for it."""

    def __init__(self) -> None:
        self._entries: list[PendingNotification] = []
        self._recorded: dict[NotificationDestination, asyncio.Event] = {}

    def record_pending(
        self, notification: Notification, *, destinations: Sequence[NotificationDestination]
    ) -> None:
        for destination in destinations:
            self._entries.append(
                PendingNotification(notification=notification, destination=destination)
            )
            self._recorded_event(destination).set()

    def set_send_ended(self, entry: PendingNotification) -> None:
        self._entries.remove(entry)

    def read_oldest(self, destination: NotificationDestination) -> PendingNotification | None:
        return next((entry for entry in self._entries if entry.destination == destination), None)

    async def wait_until_pending(self, destination: NotificationDestination) -> None:
        recorded = self._recorded_event(destination)
        # A record whose send ended before this wait resumed finds none: it waits again.
        while self.read_oldest(destination) is None:
            recorded.clear()
            await recorded.wait()

    def _recorded_event(self, destination: NotificationDestination) -> asyncio.Event:
        return self._recorded.setdefault(destination, asyncio.Event())
