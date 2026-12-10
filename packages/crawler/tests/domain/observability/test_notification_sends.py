from p2pwatch.domain.health.external_dependency import ExternalDependency, HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule, HealthState
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import (
    SendsFailedAlert,
    SendsFailedAlertEnded,
)
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.notification_sends import (
    SENDS_FAILED,
    notification_destination_dependencies,
)

_DISCORD = NotificationDestination(scheme="discord", audience=Audience.COMMUNITY)
_SECOND_DISCORD = NotificationDestination(scheme="discord", audience=Audience.COMMUNITY, ordinal=2)
_NTFY = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS)
_NODE_ID = NodeId("titar-node-1")


def _changes(rule: HealthRule, *detected: bool, on: ExternalDependency) -> list[HealthState | None]:
    """The new state of ``on`` under ``rule`` at each check, ``None`` for a check that changed
    nothing."""
    transitions = [on.record(rule=rule, detected=each) for each in detected]
    return [None if transition is None else transition.current for transition in transitions]


def _discord_dependency() -> ExternalDependency:
    return notification_destination_dependencies([_DISCORD], node_id=_NODE_ID)[_DISCORD]


def test_each_destination_has_a_dependency_of_its_own_named_after_it_and_by_no_client() -> None:
    dependencies = notification_destination_dependencies(
        [_DISCORD, _NTFY, _SECOND_DISCORD], node_id=_NODE_ID
    )

    named = [
        (destination, dependency.name, dependency.client_name, dependency.channel)
        for destination, dependency in dependencies.items()
    ]
    assert named == [
        (_DISCORD, "notifier discord community", None, None),
        (_NTFY, "notifier ntfy operations", None, None),
        (_SECOND_DISCORD, "notifier discord community 2", None, None),
    ]


def test_a_destination_s_sends_fail_at_3_failed_in_a_row_and_heal_at_3_that_worked_in_a_row() -> (
    None
):
    changes = _changes(SENDS_FAILED, *[True] * 3, *[False] * 3, on=_discord_dependency())

    assert changes == [None, None, HealthState.FAILING, None, None, HealthState.HEALTHY]


def test_two_failed_sends_in_a_row_between_sends_that_worked_never_fail() -> None:
    changes = _changes(
        SENDS_FAILED, False, True, True, False, True, True, False, on=_discord_dependency()
    )

    assert changes == [None] * 7


def test_a_destination_alerts_its_sends_failed_and_ends_once_they_pass_again() -> None:
    dependency = _discord_dependency()
    *_, failing = [dependency.record(rule=SENDS_FAILED, detected=True) for _ in range(3)]
    assert failing is not None
    assert failing.alert == HealthAlert(
        when_failing=SendsFailedAlert(notification_destination=_DISCORD, node_id=_NODE_ID),
        when_healthy_again=SendsFailedAlertEnded(
            notification_destination=_DISCORD, node_id=_NODE_ID
        ),
    )
