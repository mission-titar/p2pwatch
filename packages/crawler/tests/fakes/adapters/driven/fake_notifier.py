import asyncio
from collections.abc import Collection

from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.notification_sends import NotificationRefusedError

ONE_DESTINATION_PER_AUDIENCE = tuple(
    NotificationDestination(scheme="fake", audience=audience) for audience in Audience
)


class FakeNotifier(Notifier):
    """Keeps each notification with the audience of the destination it was sent to; refuses instead
    each send to one of ``refusing``, and never ends one to one of ``hanging``."""

    def __init__(
        self,
        destinations: tuple[NotificationDestination, ...] = ONE_DESTINATION_PER_AUDIENCE,
        *,
        refusing: Collection[NotificationDestination] = (),
        hanging: Collection[NotificationDestination] = (),
    ) -> None:
        self._destinations = destinations
        self._refusing = refusing
        self._hanging = hanging
        self.calls: list[tuple[Audience, Notification]] = []

    @property
    def node_ids(self) -> list[NodeId]:
        return [notification.node_id for _, notification in self.calls]

    def destinations(self) -> tuple[NotificationDestination, ...]:
        return self._destinations

    async def notify(
        self, destination: NotificationDestination, *, notification: Notification
    ) -> None:
        if destination in self._hanging:
            await asyncio.Event().wait()
        if destination in self._refusing:
            raise NotificationRefusedError("the service refused it (FAILURE)")
        self.calls.append((destination.audience, notification))
