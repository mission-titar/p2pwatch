"""A client's status, read every interval: a reading stays fresh for two intervals."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from p2pwatch.domain.health.external_dependency import ExternalDependency, HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.monotonic_instant import MonotonicInstant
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
from p2pwatch.domain.value_bounds import require_well_formed_text

_UNANSWERED_IN_A_ROW = 3
CLIENT_UNREACHABLE = HealthRule(name="unreachable", in_a_row=_UNANSWERED_IN_A_ROW)

_CHANNEL_DETECTED_IN_A_ROW = 6
CHANNEL_NOT_CONNECTED = HealthRule(name="not connected", in_a_row=_CHANNEL_DETECTED_IN_A_ROW)

# No wait repairs a password: one refusal tells it, one answered reading ends it.
PASSWORD_REFUSED = HealthRule(name="password refused", in_a_row=1)

# A channel whose network refuses its searches, such as Kad answering with an error.
SEARCHES_FAILED = HealthRule(name="searches failed", in_a_row=3)


def client_dependency(
    client_name: ClientName, *, status_interval: timedelta, node_id: NodeId
) -> ExternalDependency:
    """The client, judged by whether its API answers and accepts our password: "client
    amuled", unreachable for 2 min at a reading a minute."""
    name = f"client {client_name}"
    # The third unanswered reading comes two intervals after the first.
    unreachable_for = (_UNANSWERED_IN_A_ROW - 1) * status_interval
    return ExternalDependency(
        name=name,
        client_name=client_name,
        rules={
            CLIENT_UNREACHABLE: HealthAlert(
                when_failing=ClientUnreachableAlert(
                    client_name=client_name,
                    unreachable_for_seconds=unreachable_for.total_seconds(),
                    node_id=node_id,
                ),
                when_healthy_again=ClientUnreachableAlertEnded(
                    client_name=client_name, node_id=node_id
                ),
            ),
            PASSWORD_REFUSED: HealthAlert(
                when_failing=ClientPasswordRefusedAlert(client_name=client_name, node_id=node_id),
                when_healthy_again=ClientPasswordRefusedAlertEnded(
                    client_name=client_name, node_id=node_id
                ),
            ),
        },
    )


def channel_dependency(
    *, client_name: ClientName, channel: Channel, status_interval: timedelta, node_id: NodeId
) -> ExternalDependency:
    """One of the client's channels, judged by whether it is connected and whether the network
    refuses its searches: "channel amuled kad", off its network for 5 min at a reading a minute."""
    name = f"channel {client_name} {channel}"
    # Its sixth reading in a row comes five intervals after the first.
    off_for = (_CHANNEL_DETECTED_IN_A_ROW - 1) * status_interval
    return ExternalDependency(
        name=name,
        client_name=client_name,
        channel=channel,
        rules={
            CHANNEL_NOT_CONNECTED: HealthAlert(
                when_failing=ChannelNotConnectedAlert(
                    client_name=client_name,
                    channel=channel,
                    not_connected_for_seconds=off_for.total_seconds(),
                    node_id=node_id,
                ),
                when_healthy_again=ChannelNotConnectedAlertEnded(
                    client_name=client_name, channel=channel, node_id=node_id
                ),
            ),
            SEARCHES_FAILED: HealthAlert(
                when_failing=ChannelSearchesFailedAlert(
                    client_name=client_name, channel=channel, node_id=node_id
                ),
                when_healthy_again=ChannelSearchesFailedAlertEnded(
                    client_name=client_name, channel=channel, node_id=node_id
                ),
            ),
        },
    )


def is_reading_fresh(age: timedelta, *, status_interval: timedelta) -> bool:
    """Whether a reading this old still shows the client's status, for two intervals; its age is
    monotonic."""
    return age <= 2 * status_interval


@dataclass(kw_only=True, frozen=True)
class ChannelStatus:
    """``connectable``: peers can connect to us; ``None`` when the client cannot tell."""

    channel: Channel
    connected: bool
    connectable: bool | None


@dataclass(kw_only=True, frozen=True)
class ClientStatus:
    version: str | None
    channels: tuple[ChannelStatus, ...]

    def __post_init__(self) -> None:
        require_well_formed_text(self.version, error_label="a client status's version")


@dataclass(kw_only=True, frozen=True)
class StatusReading:
    read_at: datetime  # for display: a reading's age is measured on the monotonic clock
    status: ClientStatus | None  # None: the client's API did not answer


@dataclass(kw_only=True, frozen=True)
class PublishedReading:
    reading: StatusReading
    published_at: MonotonicInstant
