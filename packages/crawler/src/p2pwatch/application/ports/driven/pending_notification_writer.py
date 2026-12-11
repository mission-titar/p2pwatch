"""``PendingNotificationWriter``: records the notifications left to send and the sends ended."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from p2pwatch.domain.observability.notification_sends import PendingNotification


class PendingNotificationWriter(ABC):
    """Records each notification left to send, on the crawler's loop, such as a tier rise."""

    @abstractmethod
    def record_pending(
        self, notification: Notification, *, destinations: Sequence[NotificationDestination]
    ) -> None:
        """Records ``notification`` pending for each of ``destinations``, such as the community's
        Discord webhook, after those already pending; none for none."""

    @abstractmethod
    def set_send_ended(self, entry: PendingNotification) -> None:
        """Ends ``entry``'s send, sent or not: the reader no longer returns it."""
