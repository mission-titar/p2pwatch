import pytest

from p2pwatch.domain.health.health_rule import HealthRule, HealthState

# Each check as the rule remembers it: whether it detected its case.
_DETECTED, _NOT_DETECTED = True, False

_UNREACHABLE = HealthRule(name="unreachable", in_a_row=3)


def _state(*latest_detected: bool, previous: HealthState) -> HealthState:
    return _UNREACHABLE.state_after(latest_detected, previous=previous)


def test_3_detections_in_a_row_make_it_failing() -> None:
    assert _state(_DETECTED, _DETECTED, _DETECTED, previous=HealthState.HEALTHY) is (
        HealthState.FAILING
    )
    assert _state(_NOT_DETECTED, _DETECTED, _DETECTED, previous=HealthState.HEALTHY) is (
        HealthState.HEALTHY
    )


def test_a_failing_rule_turns_healthy_once_not_detected_3_times_in_a_row() -> None:
    assert _state(_DETECTED, _NOT_DETECTED, _NOT_DETECTED, previous=HealthState.FAILING) is (
        HealthState.FAILING
    )
    assert _state(_NOT_DETECTED, _NOT_DETECTED, _NOT_DETECTED, previous=HealthState.FAILING) is (
        HealthState.HEALTHY
    )


def test_fewer_checks_than_in_a_row_keep_the_previous_state() -> None:
    assert _state(_DETECTED, _DETECTED, previous=HealthState.HEALTHY) is HealthState.HEALTHY
    assert _state(_NOT_DETECTED, _NOT_DETECTED, previous=HealthState.FAILING) is (
        HealthState.FAILING
    )


def test_only_the_latest_checks_in_a_row_count() -> None:
    older_detected = (_DETECTED, _DETECTED)
    latest = (*older_detected, _NOT_DETECTED, _NOT_DETECTED, _NOT_DETECTED)
    assert _state(*latest, previous=HealthState.FAILING) is HealthState.HEALTHY


@pytest.mark.parametrize("in_a_row", [0, -1])
def test_a_rule_needs_at_least_1_check_in_a_row(in_a_row: int) -> None:
    with pytest.raises(ValueError, match="^'x' needs at least 1 check in a row$"):
        HealthRule(name="x", in_a_row=in_a_row)


def test_a_rule_of_1_in_a_row_follows_each_check() -> None:
    rule = HealthRule(name="disk", in_a_row=1)
    assert rule.state_after((_DETECTED,), previous=HealthState.HEALTHY) is HealthState.FAILING
    assert rule.state_after((_NOT_DETECTED,), previous=HealthState.FAILING) is HealthState.HEALTHY
