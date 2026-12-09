"""The notifier's job, one per service: sends each notification left for it in the outbox, the
oldest first, such as a tier rise to the community's Discord webhook, and records how it went."""

import asyncio
from collections.abc import Mapping, Sequence
from typing import Literal

from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.steps.job import Job
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.observability.notification_sends import (
    SENDS_FAILED,
    NotificationRefusedError,
    PendingNotification,
)
from p2pwatch.domain.observability.notification_service import NotificationService

# How a send that met no bug ended: failed is refused by its service, or past the timeout.
type _SendEnd = Literal["sent", "failed"]


class NotificationSender(Job):
    """Sends the oldest notification left for its service at each iteration, such as the community's
    Discord webhook, an iteration waiting until the outbox holds one; a cancelled send keeps its
    entry."""

    def __init__(
        self,
        *,
        service: NotificationService,
        outbox: NotificationOutbox,
        notifier: Notifier,
        notification_timeout_seconds: float,
        node_health: NodeHealth,
        service_dependencies: Mapping[NotificationService, ExternalDependency],
        logger: Logger,
    ) -> None:
        self._service = service
        self._outbox = outbox
        self._notifier = notifier
        self._notification_timeout_seconds = notification_timeout_seconds
        self._node_health = node_health
        self._service_dependency = service_dependencies[service]
        self._logger = logger

    def __str__(self) -> str:
        return f"notification sending {self._service}"

    async def wait_for_next_iteration(self) -> None:
        """Returns once the outbox holds a notification for its service."""
        await self._outbox.wait_for_an_entry(self._service)

    async def run_once(self) -> None:
        """Sends its service's oldest notification within the notification timeout, then removes
        it: a refusal recorded on its service, a bug raised."""
        entry = self._outbox.oldest(self._service)
        if entry is None:
            return
        end = await self._end_of_send(
            entry
        )  # a cancellation keeps the entry for the next iteration
        self._outbox.remove(entry)
        if isinstance(end, Exception):
            raise end
        detected = end == "failed"
        await self._node_health.record(
            on=self._service_dependency, rule=SENDS_FAILED, detected=detected
        )

    async def send_what_is_left(self) -> bool:
        """Sends every notification left for its service, the oldest first, as its iterations do, a
        bug logged with its trace; whether it took an iteration, which may have left another."""
        took_an_iteration = self._outbox.oldest(self._service) is not None
        while self._outbox.oldest(self._service) is not None:
            try:
                await self.run_once()
            except Exception as error:  # the boundary of an iteration, the supervisor gone by now
                self._logger.exception("bug in %s", self, error=error)
        return took_an_iteration

    async def _end_of_send(self, entry: PendingNotification) -> _SendEnd | Exception:
        """How the send of ``entry`` ended, a failed one logged in one line, a bug returned."""
        dependency_name = self._service_dependency.name
        try:
            raised = await asyncio.wait_for(
                self._raised_by(entry), timeout=self._notification_timeout_seconds
            )
        except TimeoutError:
            seconds = self._notification_timeout_seconds
            message = "%s: notification not sent: past its timeout of %g s"
            self._logger.warning(message, dependency_name, seconds)
            return "failed"
        if raised is None:
            return "sent"
        if isinstance(raised, NotificationRefusedError):
            self._logger.warning("%s: notification not sent: %s", dependency_name, raised)
            return "failed"
        return raised

    async def _raised_by(self, entry: PendingNotification) -> Exception | None:
        """What the notifier raised, if anything: returned, so that a ``TimeoutError`` of its own
        is never read as the send past its timeout."""
        try:
            await self._notifier.notify(entry.service, notification=entry.notification)
        except Exception as error:  # the boundary of a send, by design
            return error
        return None


async def empty_the_outbox(senders: Sequence[NotificationSender]) -> None:
    """Has each of ``senders`` send what is left for its service, all at once, again while a send
    left another, such as a service's refusals alert: at the shutdown, once every job stopped."""
    took_an_iteration = True
    while took_an_iteration:
        async with asyncio.TaskGroup() as each_service:
            sending = [each_service.create_task(s.send_what_is_left()) for s in senders]
        took_an_iteration = any(task.result() for task in sending)
