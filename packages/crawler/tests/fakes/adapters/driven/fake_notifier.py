import asyncio
from collections.abc import Collection

from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_sends import NotificationRefusedError
from p2pwatch.domain.observability.notification_service import Audience, NotificationService

ONE_SERVICE_PER_AUDIENCE = tuple(
    NotificationService(scheme="fake", audience=audience) for audience in Audience
)


class FakeNotifier(Notifier):
    """Keeps each notification with the audience of the service it was sent to; refuses instead
    each send to one of ``refusing``, and never ends one to one of ``hanging``."""

    def __init__(
        self,
        services: tuple[NotificationService, ...] = ONE_SERVICE_PER_AUDIENCE,
        *,
        refusing: Collection[NotificationService] = (),
        hanging: Collection[NotificationService] = (),
    ) -> None:
        self._services = services
        self._refusing = refusing
        self._hanging = hanging
        self.calls: list[tuple[Audience, Notification]] = []

    @property
    def node_ids(self) -> list[NodeId]:
        return [notification.node_id for _, notification in self.calls]

    def services(self) -> tuple[NotificationService, ...]:
        return self._services

    async def notify(self, service: NotificationService, *, notification: Notification) -> None:
        if service in self._hanging:
            await asyncio.Event().wait()
        if service in self._refusing:
            raise NotificationRefusedError("the service refused it (FAILURE)")
        self.calls.append((service.audience, notification))
