from p2pwatch.domain.health.external_dependency import (
    ExternalDependency,
    HealthAlert,
    HealthTransition,
)
from p2pwatch.domain.health.health_rule import HealthRule, HealthState
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.observability.events import (
    ClientPasswordRefusedAlert,
    ClientPasswordRefusedAlertEnded,
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
)

_UNREACHABLE = HealthRule(name="unreachable", in_a_row=3)
_PASSWORD_REFUSED = HealthRule(name="password refused", in_a_row=3)
_NODE_ID = NodeId("titar-node-1")
_AMULED = ClientName("amuled")


def _unreachable_alert(client_name: ClientName) -> HealthAlert:
    return HealthAlert(
        when_failing=ClientUnreachableAlert(
            client_name=client_name, unreachable_for_seconds=120.0, node_id=_NODE_ID
        ),
        when_healthy_again=ClientUnreachableAlertEnded(client_name=client_name, node_id=_NODE_ID),
    )


_UNREACHABLE_ALERT = _unreachable_alert(_AMULED)
_PASSWORD_ALERT = HealthAlert(
    when_failing=ClientPasswordRefusedAlert(client_name=_AMULED, node_id=_NODE_ID),
    when_healthy_again=ClientPasswordRefusedAlertEnded(client_name=_AMULED, node_id=_NODE_ID),
)


def _amule() -> ExternalDependency:
    return ExternalDependency(
        name="client amuled",
        client_name=_AMULED,
        rules={_UNREACHABLE: _UNREACHABLE_ALERT, _PASSWORD_REFUSED: _PASSWORD_ALERT},
    )


def test_the_type_refuses_a_rule_without_an_alert_and_an_alert_without_an_end() -> None:
    # mypy fails the gate on an unused ignore, the day the type accepts either again.
    ExternalDependency(name="client amuled", client_name=_AMULED, rules={_UNREACHABLE: None})  # type: ignore[dict-item]
    HealthAlert(when_failing=_UNREACHABLE_ALERT.when_failing, when_healthy_again=None)  # type: ignore[arg-type]


def test_an_alert_built_anew_for_its_subject_is_its_key_one_for_another_subject_is_not() -> None:
    open_alerts = {_UNREACHABLE_ALERT}
    assert _unreachable_alert(_AMULED) in open_alerts
    assert _unreachable_alert(ClientName("amuled 2")) not in open_alerts


def test_the_third_detection_in_a_row_returns_the_change_to_failing() -> None:
    amule = _amule()
    assert amule.record(rule=_UNREACHABLE, detected=True) is None
    assert amule.record(rule=_UNREACHABLE, detected=True) is None
    assert amule.record(rule=_UNREACHABLE, detected=True) == HealthTransition(
        alert=_UNREACHABLE_ALERT, previous=HealthState.HEALTHY, current=HealthState.FAILING
    )


def test_a_fourth_detection_changes_nothing() -> None:
    amule = _amule()
    for _ in range(3):
        amule.record(rule=_UNREACHABLE, detected=True)
    assert amule.record(rule=_UNREACHABLE, detected=True) is None


def test_a_dependency_starts_healthy_so_checks_not_detected_change_nothing() -> None:
    amule = _amule()
    assert [amule.record(rule=_UNREACHABLE, detected=False) for _ in range(10)] == [None] * 10


def test_a_check_counts_only_for_the_rule_it_is_recorded_for() -> None:
    amule = _amule()
    for _ in range(2):
        amule.record(rule=_PASSWORD_REFUSED, detected=True)
    # "unreachable" has seen one detection alone: it stays healthy.
    assert amule.record(rule=_UNREACHABLE, detected=True) is None


def _changes(checks: list[bool]) -> list[tuple[int, HealthState]]:
    """Each change of state under "unreachable", with the number of the check that caused it,
    counted from 1."""
    amule = _amule()
    transitions = [amule.record(rule=_UNREACHABLE, detected=detected) for detected in checks]
    return [(n, t.current) for n, t in enumerate(transitions, start=1) if t is not None]


def test_3_checks_not_detected_then_3_detected_over_and_over_change_its_state_at_each_cycle() -> (
    None
):
    pattern = ([False] * 3 + [True] * 3) * 20
    # Failing at each third detection, the 6th check, the 12th...; healthy 3 checks later.
    assert _changes(pattern + [False] * 10) == [
        (n, HealthState.FAILING if n % 6 == 0 else HealthState.HEALTHY) for n in range(6, 124, 3)
    ]


def test_after_failing_it_turns_healthy_at_the_third_check_not_detected() -> None:
    assert _changes([True] * 3 + [False] * 3) == [
        (3, HealthState.FAILING),
        (6, HealthState.HEALTHY),
    ]
