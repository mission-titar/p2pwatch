from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from tests.fakes.adapters.driven.fake_notifier import ONE_DESTINATION_PER_AUDIENCE


class FakeRaisingNotifier(Notifier):
    """Raises ``error`` at every send, such as a refusal or a bug of its own, counting the sends."""

    def __init__(
        self,
        error: Exception,
        *,
        destinations: tuple[NotificationDestination, ...] = ONE_DESTINATION_PER_AUDIENCE,
    ) -> None:
        self._error = error
        self._destinations = destinations
        self.sends = 0

    def destinations(self) -> tuple[NotificationDestination, ...]:
        return self._destinations

    async def notify(
        self, destination: NotificationDestination, *, notification: Notification
    ) -> None:
        self.sends += 1
        raise self._error
