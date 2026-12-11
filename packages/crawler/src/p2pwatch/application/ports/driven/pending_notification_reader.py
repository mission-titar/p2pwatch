"""``PendingNotificationReader``: reads the notifications left to send."""

from abc import ABC, abstractmethod

from p2pwatch.domain.observability.notification_destination import NotificationDestination
from p2pwatch.domain.observability.notification_sends import PendingNotification


class PendingNotificationReader(ABC):
    """Reads the notifications left to send, the oldest first, on the crawler's loop."""

    @abstractmethod
    def read_oldest(self, destination: NotificationDestination) -> PendingNotification | None:
        """The oldest notification pending for ``destination``, such as the community's Discord
        webhook, ``None`` when none is."""

    @abstractmethod
    async def wait_until_pending(self, destination: NotificationDestination) -> None:
        """Returns once a notification is pending for ``destination``, at once if one is."""
