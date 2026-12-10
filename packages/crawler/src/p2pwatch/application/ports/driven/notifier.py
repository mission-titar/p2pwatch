"""``Notifier``: fed by the dispatch step, ``ObservabilityDispatcher`` (spec Plan E §3)."""

from abc import ABC, abstractmethod

from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_destination import NotificationDestination


class Notifier(ABC):
    """Sends notifications to the destinations it lists, such as the community's Discord webhook."""

    @abstractmethod
    def destinations(self) -> tuple[NotificationDestination, ...]:
        """Its destinations, in the order configured: equal from a notifier built anew on the same
        configuration, so the shutdown's own notifier sends to the destinations the node judges."""

    @abstractmethod
    async def notify(
        self, destination: NotificationDestination, *, notification: Notification
    ) -> None:
        """Sends one notification to ``destination``, under the name of the node it carries; raises
        ``NotificationRefusedError`` when the destination refuses it."""
