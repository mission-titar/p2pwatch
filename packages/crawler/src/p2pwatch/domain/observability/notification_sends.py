"""The sends of the notifications: the destinations the notifier sends to, a notification left to
send to one, the error a refused send raises, and each destination's dependency, judged on its
sends that failed."""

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
from p2pwatch.domain.observability.notification_destination import NotificationDestination


class NotificationRefusedError(ExpectedError):
    """A notification destination refused a send, such as a Discord webhook answering 404."""


@dataclass(kw_only=True, frozen=True)
class PendingNotification:
    """A notification left to send to one destination, such as a tier rise for the community's
    Discord webhook: one entry of the outbox."""

    notification: Notification
    destination: NotificationDestination


# A send refused or past the notification timeout is detected; a bug of the notifier is not.
SENDS_FAILED = HealthRule(name="sends failed", in_a_row=3)


def notification_destination_dependencies(
    destinations: Iterable[NotificationDestination], *, node_id: NodeId
) -> dict[NotificationDestination, ExternalDependency]:
    """A dependency per destination, judged on its failed sends: "notifier discord community"."""
    return {
        destination: _destination_dependency(destination, node_id=node_id)
        for destination in destinations
    }


def _destination_dependency(
    destination: NotificationDestination, *, node_id: NodeId
) -> ExternalDependency:
    name = f"notifier {destination}"
    alert = HealthAlert(
        when_failing=SendsFailedAlert(notification_destination=destination, node_id=node_id),
        when_healthy_again=SendsFailedAlertEnded(
            notification_destination=destination, node_id=node_id
        ),
    )
    return ExternalDependency(name=name, client_name=None, rules={SENDS_FAILED: alert})
