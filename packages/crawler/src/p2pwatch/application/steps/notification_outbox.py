"""The notifications left to send, such as a tier rise for the community's Discord webhook: an
iteration leaves one without awaiting anything, and the notifier's job sends it; in memory only,
so the notifications left at an abrupt stop are lost."""

from collections.abc import Sequence

from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from p2pwatch.domain.observability.notification_sends import PendingNotification
from p2pwatch.domain.wake_subject import WakeSubject


class NotificationOutbox:
    """The notifications left to send, in memory, one entry per notification and destination, the
    oldest first."""

    def __init__(self, *, waker: Waker) -> None:
        self._waker = waker
        self._entries: list[PendingNotification] = []

    def leave(
        self, notification: Notification, *, destinations: Sequence[NotificationDestination]
    ) -> None:
        """Adds an entry for each of ``destinations``, such as the community's Discord webhook, and
        wakes the notifier's job; none for none, as on a node without notifications."""
        if not destinations:
            return
        self._entries.extend(
            PendingNotification(notification=notification, destination=destination)
            for destination in destinations
        )
        self._waker.wake(WakeSubject.NOTIFICATION)

    def oldest(self, destination: NotificationDestination) -> PendingNotification | None:
        """The oldest entry for ``destination``, such as the community's Discord webhook, ``None``
        when it holds none."""
        return next((entry for entry in self._entries if entry.destination == destination), None)

    def remove(self, entry: PendingNotification) -> None:
        """Removes ``entry`` once its send has ended."""
        self._entries.remove(entry)

    async def wait_for_an_entry(self, destination: NotificationDestination) -> None:
        """Returns once it holds an entry for ``destination``, at once if it already does."""
        # A wake left for another destination, or by a notification since sent, finds none.
        while self.oldest(destination) is None:
            await self._waker.wait(WakeSubject.NOTIFICATION)
