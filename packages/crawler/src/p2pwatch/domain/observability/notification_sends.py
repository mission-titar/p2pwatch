"""The sends of the notifications: the services the notifier sends to, a notification left to send
to one, the error a refused send raises, and each service's dependency, judged on its sends that
failed."""

from collections.abc import Iterable
from dataclasses import dataclass

from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.health.external_dependency import ExternalDependency, HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import (
    SendsFailedAlert,
    SendsFailedAlertEnded,
)
from p2pwatch.domain.observability.notification import Notification
from p2pwatch.domain.observability.notification_service import NotificationService


class NotificationRefusedError(ExpectedError):
    """A notification service refused a send, such as a Discord webhook answering 404."""


@dataclass(kw_only=True, frozen=True)
class PendingNotification:
    """A notification left to send to one service, such as a tier rise for the community's
    Discord webhook: one entry of the outbox."""

    notification: Notification
    service: NotificationService


# A send refused or past the notification timeout is detected; a bug of the notifier is not.
SENDS_FAILED = HealthRule(name="sends failed", in_a_row=3)


def notification_service_dependencies(
    services: Iterable[NotificationService], *, node_id: NodeId
) -> dict[NotificationService, ExternalDependency]:
    """A dependency per service, judged on its sends that failed: "notifier discord community"."""
    return {service: _service_dependency(service, node_id=node_id) for service in services}


def _service_dependency(service: NotificationService, *, node_id: NodeId) -> ExternalDependency:
    name = f"notifier {service}"
    alert = HealthAlert(
        when_failing=SendsFailedAlert(notification_service=service, node_id=node_id),
        when_healthy_again=SendsFailedAlertEnded(notification_service=service, node_id=node_id),
    )
    return ExternalDependency(name=name, client_name=None, rules={SENDS_FAILED: alert})
