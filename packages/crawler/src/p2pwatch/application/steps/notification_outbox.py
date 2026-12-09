"""The notifications left to send, such as a tier rise for the community's Discord webhook: an
iteration leaves one without awaiting anything, and the notifier's job sends it; in memory only,
so the notifications left at an abrupt stop are lost."""

from collections.abc import Sequence

from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_sends import PendingNotification
from p2pwatch.domain.observability.notification_service import NotificationService
from p2pwatch.domain.wake_subject import WakeSubject


class NotificationOutbox:
    """The notifications left to send, in memory, one entry per notification and service, the
    oldest first."""

    def __init__(self, *, waker: Waker) -> None:
        self._waker = waker
        self._entries: list[PendingNotification] = []

    def leave(self, notification: Notification, *, services: Sequence[NotificationService]) -> None:
        """Adds an entry for each of ``services``, such as the community's Discord webhook, and
        wakes the notifier's job; none for none, as on a node without notifications."""
        if not services:
            return
        self._entries.extend(
            PendingNotification(notification=notification, service=service) for service in services
        )
        self._waker.wake(WakeSubject.NOTIFICATION)

    def oldest(self, service: NotificationService) -> PendingNotification | None:
        """The entry left first for ``service``, such as the community's Discord webhook, ``None``
        when it holds none."""
        return next((entry for entry in self._entries if entry.service == service), None)

    def remove(self, entry: PendingNotification) -> None:
        """Removes ``entry`` once its send has ended."""
        self._entries.remove(entry)

    async def wait_for_an_entry(self, service: NotificationService) -> None:
        """Returns once it holds an entry for ``service``, at once if it already does."""
        # A wake left for another service, or by a notification since sent, finds none.
        while self.oldest(service) is None:
            await self._waker.wait(WakeSubject.NOTIFICATION)
