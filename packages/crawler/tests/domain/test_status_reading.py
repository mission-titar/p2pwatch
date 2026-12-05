import dataclasses
from datetime import timedelta

import pytest

from p2pwatch.domain.health.external_dependency import ExternalDependency, HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule, HealthState
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.observability.events import (
    ChannelNotConnectedAlert,
    ChannelNotConnectedAlertEnded,
    ChannelSearchesFailedAlert,
    ChannelSearchesFailedAlertEnded,
    ClientPasswordRefusedAlert,
    ClientPasswordRefusedAlertEnded,
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
)
from p2pwatch.domain.status_reading import (
    CHANNEL_NOT_CONNECTED,
    CLIENT_UNREACHABLE,
    PASSWORD_REFUSED,
    SEARCHES_FAILED,
    ChannelStatus,
    ClientStatus,
    channel_dependency,
    client_dependency,
    is_reading_fresh,
)
from tests.support.domain.value_bounds import NOT_WELL_FORMED_TEXTS, WELL_FORMED_TEXTS

_AMULED = ClientName("amuled")
_KAD = Channel("kad")
_NODE_ID = NodeId("titar-node-1")
_A_MINUTE = timedelta(minutes=1)
_TWO_SECONDS = timedelta(seconds=2)


def _alert_of(dependency: ExternalDependency, *, rule: HealthRule) -> HealthAlert:
    """The alert ``rule`` carries on ``dependency``, read off its first change to failing."""
    *_, failing = [dependency.record(rule=rule, detected=True) for _ in range(rule.in_a_row)]
    assert failing is not None
    return failing.alert


def test_a_reading_stays_fresh_for_two_status_intervals() -> None:
    assert is_reading_fresh(timedelta(0), status_interval=_TWO_SECONDS)
    assert is_reading_fresh(timedelta(seconds=4), status_interval=_TWO_SECONDS)


def test_a_reading_older_than_two_status_intervals_is_not_fresh() -> None:
    age = timedelta(seconds=4, microseconds=1)
    assert not is_reading_fresh(age, status_interval=_TWO_SECONDS)


def test_a_client_status_is_frozen_and_holds_its_channels() -> None:
    kad = ChannelStatus(channel=Channel("kad"), connected=True, connectable=None)
    status = ClientStatus(version="3.0.1", channels=(kad,))

    assert status.channels[0].connectable is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        kad.connected = False  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        status.version = None  # type: ignore[misc]


@pytest.mark.parametrize("version", NOT_WELL_FORMED_TEXTS)
def test_a_client_status_refuses_a_version_that_is_not_valid_utf8(version: str) -> None:
    with pytest.raises(ValueError, match="^a client status's version is not valid UTF-8$"):
        ClientStatus(version=version, channels=())


@pytest.mark.parametrize("version", [*WELL_FORMED_TEXTS, None])
def test_a_client_status_holds_a_valid_non_ascii_version_or_none(version: str | None) -> None:
    assert ClientStatus(version=version, channels=()).version == version


def test_the_client_s_dependency_is_named_after_it_and_fails_at_3_unanswered_readings() -> None:
    client = client_dependency(_AMULED, status_interval=_A_MINUTE, node_id=_NODE_ID)
    assert (client.name, client.client_name, client.channel) == ("client amuled", "amuled", None)
    transitions = [client.record(rule=CLIENT_UNREACHABLE, detected=True) for _ in range(3)]
    assert [t and t.current for t in transitions] == [None, None, HealthState.FAILING]


def test_the_client_fails_at_one_refused_password_and_heals_at_the_first_answer() -> None:
    client = client_dependency(_AMULED, status_interval=_A_MINUTE, node_id=_NODE_ID)

    refused = client.record(rule=PASSWORD_REFUSED, detected=True)
    answered = client.record(rule=PASSWORD_REFUSED, detected=False)

    assert [t and t.current for t in (refused, answered)] == [
        HealthState.FAILING,
        HealthState.HEALTHY,
    ]


def test_a_channel_s_dependency_is_named_after_it_and_holds_the_not_connected_rule() -> None:
    kad = channel_dependency(
        client_name=_AMULED, channel=_KAD, status_interval=_A_MINUTE, node_id=_NODE_ID
    )
    assert (kad.name, kad.client_name, kad.channel) == ("channel amuled kad", "amuled", "kad")
    # A rule the dependency lacks would raise at its first record.
    assert kad.record(rule=CHANNEL_NOT_CONNECTED, detected=True) is None


def test_a_channel_s_searches_fail_at_3_refused_in_a_row_and_heal_at_3_that_ran() -> None:
    kad = channel_dependency(
        client_name=_AMULED, channel=_KAD, status_interval=_A_MINUTE, node_id=_NODE_ID
    )

    refused = [kad.record(rule=SEARCHES_FAILED, detected=True) for _ in range(3)]
    ran = [kad.record(rule=SEARCHES_FAILED, detected=False) for _ in range(3)]

    assert [t and t.current for t in refused] == [None, None, HealthState.FAILING]
    assert [t and t.current for t in ran] == [None, None, HealthState.HEALTHY]


def test_the_client_unreachable_alerts_two_intervals_after_its_first_unanswered_reading() -> None:
    client = client_dependency(_AMULED, status_interval=_TWO_SECONDS, node_id=_NODE_ID)
    assert _alert_of(client, rule=CLIENT_UNREACHABLE) == HealthAlert(
        when_failing=ClientUnreachableAlert(
            client_name=_AMULED, unreachable_for_seconds=4.0, node_id=_NODE_ID
        ),
        when_healthy_again=ClientUnreachableAlertEnded(client_name=_AMULED, node_id=_NODE_ID),
    )


def test_a_refused_password_alerts_at_once_and_ends_once_accepted_again() -> None:
    client = client_dependency(_AMULED, status_interval=_A_MINUTE, node_id=_NODE_ID)
    assert _alert_of(client, rule=PASSWORD_REFUSED) == HealthAlert(
        when_failing=ClientPasswordRefusedAlert(client_name=_AMULED, node_id=_NODE_ID),
        when_healthy_again=ClientPasswordRefusedAlertEnded(client_name=_AMULED, node_id=_NODE_ID),
    )


def test_a_channel_off_its_network_alerts_five_intervals_after_its_first_reading_off_it() -> None:
    kad = channel_dependency(
        client_name=_AMULED, channel=_KAD, status_interval=_TWO_SECONDS, node_id=_NODE_ID
    )
    assert _alert_of(kad, rule=CHANNEL_NOT_CONNECTED) == HealthAlert(
        when_failing=ChannelNotConnectedAlert(
            client_name=_AMULED, channel=_KAD, not_connected_for_seconds=10.0, node_id=_NODE_ID
        ),
        when_healthy_again=ChannelNotConnectedAlertEnded(
            client_name=_AMULED, channel=_KAD, node_id=_NODE_ID
        ),
    )


def test_a_channel_s_searches_refused_alert_at_the_third_and_end_once_accepted_again() -> None:
    kad = channel_dependency(
        client_name=_AMULED, channel=_KAD, status_interval=_A_MINUTE, node_id=_NODE_ID
    )
    assert _alert_of(kad, rule=SEARCHES_FAILED) == HealthAlert(
        when_failing=ChannelSearchesFailedAlert(
            client_name=_AMULED, channel=_KAD, node_id=_NODE_ID
        ),
        when_healthy_again=ChannelSearchesFailedAlertEnded(
            client_name=_AMULED, channel=_KAD, node_id=_NODE_ID
        ),
    )
