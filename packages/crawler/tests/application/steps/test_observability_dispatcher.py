"""The dispatch step: log + metrics always; a notification left for each destination of its
audience, for the notifier's job to send."""

import asyncio
from collections.abc import Sequence
from typing import Literal

import pytest

from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.application.steps.observability_dispatcher import ObservabilityDispatcher
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import DecisionRecord
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability import events as ev
from p2pwatch.domain.observability.node_metric import (
    NodeCounter,
    NodeGauge,
    NodeMetricSample,
)
from p2pwatch.domain.observability.notification import (
    CompletedDownload,
    Notification,
    RelayedLogLine,
    TierRise,
)
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.severity import Severity
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_notifier import ONE_DESTINATION_PER_AUDIENCE

_NODE_ID = NodeId("titar-node-1")
_COMPLETED = ev.DownloadCompleted(
    file=FileKey(network=Network.ED2K, native_id="a" * 32),
    filename="Keroro 062.avi",
    target_titles=(ev.TargetTitle(target_id=TargetId("062A"), title="t"),),
    node_id=_NODE_ID,
)
_COMPLETED_NOTIFICATION = CompletedDownload(
    target_titles=(ev.TargetTitle(target_id=TargetId("062A"), title="t"),),
    filename="Keroro 062.avi",
    node_id=_NODE_ID,
)

_DISCORD = NotificationDestination(scheme="discord", audience=Audience.COMMUNITY)
_NTFY = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS)
_SECOND_DISCORD = NotificationDestination(scheme="discord", audience=Audience.COMMUNITY, ordinal=2)


class _Left:
    """Keeps each notification the dispatcher leaves, with the destinations it is left for."""

    def __init__(self) -> None:
        self.notifications: list[tuple[Notification, tuple[NotificationDestination, ...]]] = []

    def __call__(
        self, notification: Notification, *, destinations: Sequence[NotificationDestination]
    ) -> None:
        self.notifications.append((notification, tuple(destinations)))


def _dispatcher(
    node_metric_store: InMemoryNodeMetricStore,
    *,
    left: _Left | None = None,
    logger: FakeLogger | None = None,
    destinations: Sequence[NotificationDestination] = ONE_DESTINATION_PER_AUDIENCE,
) -> ObservabilityDispatcher:
    return ObservabilityDispatcher(
        logger=logger or FakeLogger(),
        node_metric_writer=node_metric_store,
        leave_notification=left or _Left(),
        destinations=destinations,
    )


@pytest.mark.asyncio
async def test_logs_and_writes_node_metrics_no_audience() -> None:
    node_metric_store, left = InMemoryNodeMetricStore(), _Left()
    await _dispatcher(node_metric_store, left=left).dispatch(
        ev.ObservationRecorded(client_name=ClientName("amuled"), channel=Channel("ed2k"))
    )
    assert node_metric_store.read_samples() == (
        NodeMetricSample(
            node_metric=NodeCounter.OBSERVATIONS,
            labels=(("client", "amuled"), ("channel", "ed2k")),
            value=1.0,
        ),
    )
    assert left.notifications == []  # ObservationRecorded has no audience


@pytest.mark.asyncio
async def test_two_node_metrics_one_event() -> None:
    node_metric_store = InMemoryNodeMetricStore()
    await _dispatcher(node_metric_store).dispatch(
        ev.ChannelStatusSampled(
            client_name=ClientName("amuled"),
            channel=Channel("kad"),
            connected=True,
            connectable=True,
        )
    )
    labels = (("client", "amuled"), ("channel", "kad"))
    assert set(node_metric_store.read_samples()) == {
        NodeMetricSample(node_metric=NodeGauge.CHANNEL_CONNECTED, labels=labels, value=1.0),
        NodeMetricSample(node_metric=NodeGauge.CHANNEL_CONNECTABLE, labels=labels, value=1.0),
    }


@pytest.mark.asyncio
async def test_writes_each_counter_increment_and_gauge_setting_to_the_node_metric_store() -> None:
    node_metric_store = InMemoryNodeMetricStore()
    dispatcher = _dispatcher(node_metric_store)
    await dispatcher.dispatch(ev.ClientUnreachable(client_name=ClientName("amuled")))
    await dispatcher.dispatch(ev.FreeSpaceSampled(free_bytes=5_000))
    assert set(node_metric_store.read_samples()) == {
        NodeMetricSample(
            node_metric=NodeCounter.CLIENT_UNREACHABLE, labels=(("client", "amuled"),), value=1.0
        ),
        NodeMetricSample(node_metric=NodeGauge.DISK_FREE_BYTES, labels=(), value=5_000.0),
    }


@pytest.mark.asyncio
async def test_relays_the_log_line_under_the_events_node() -> None:
    left = _Left()
    await _dispatcher(InMemoryNodeMetricStore(), left=left).dispatch(
        ev.CrawlerStarted(download_enabled=True, node_id=_NODE_ID)
    )
    assert left.notifications == [
        (
            RelayedLogLine(
                message="🟢 node online (download on)",
                detail="alerts reset",
                severity=Severity.INFO,
                node_id=_NODE_ID,
            ),
            (ONE_DESTINATION_PER_AUDIENCE[1],),
        )
    ]


@pytest.mark.asyncio
async def test_logs_the_message_but_notifies_the_plans_notification() -> None:
    logger, left = FakeLogger(), _Left()
    download = DecisionRecord(
        target_id=TargetId("062A"), rule_name="rule", tier=DecisionTier.DOWNLOAD
    )
    change = ev.DecisionChange(
        target_id=TargetId("062A"),
        title="Les demoiselles cambrioleuses",
        previous_decision=None,
        new_decision=download,
    )
    await _dispatcher(InMemoryNodeMetricStore(), left=left, logger=logger).dispatch(
        ev.DecisionsRecorded(
            file=FileKey(network=Network.ED2K, native_id="a" * 32),
            filename="Keroro 062.avi",
            size_bytes=1024,
            changes=(change,),
            node_id=_NODE_ID,
        )
    )
    assert logger.lines[-1].message.startswith("decisions for Keroro 062.avi")
    assert left.notifications == [
        (
            TierRise(
                tier=DecisionTier.DOWNLOAD,
                target_titles=(
                    ev.TargetTitle(
                        target_id=TargetId("062A"), title="Les demoiselles cambrioleuses"
                    ),
                ),
                file=FileKey(network=Network.ED2K, native_id="a" * 32),
                filename="Keroro 062.avi",
                size_bytes=1024,
                node_id=_NODE_ID,
            ),
            (ONE_DESTINATION_PER_AUDIENCE[0],),
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("event", "level"),
    [
        (
            ev.ObservationRecorded(client_name=ClientName("amuled"), channel=Channel("ed2k")),
            "debug",
        ),
        (ev.CrawlerStarted(download_enabled=True, node_id=_NODE_ID), "info"),
        (_COMPLETED, "info"),  # a success
        (ev.ClientUnreachable(client_name=ClientName("amuled")), "warning"),
    ],
)
async def test_each_severity_logs_at_its_level(
    *, event: ev.Event, level: Literal["debug", "info", "warning"]
) -> None:
    logger = FakeLogger()
    await _dispatcher(InMemoryNodeMetricStore(), logger=logger).dispatch(event)
    assert [line.level for line in logger.lines] == [level]


@pytest.mark.asyncio
async def test_a_notification_is_left_for_each_destination_of_its_audience() -> None:
    left = _Left()
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), left=left, destinations=(_DISCORD, _NTFY, _SECOND_DISCORD)
    )

    await dispatcher.dispatch(_COMPLETED)

    assert left.notifications == [(_COMPLETED_NOTIFICATION, (_DISCORD, _SECOND_DISCORD))]


@pytest.mark.asyncio
async def test_a_notification_is_left_for_every_destination_of_its_audience_but_one_skipped() -> (
    None
):
    left, slack = _Left(), NotificationDestination(scheme="slack", audience=Audience.OPERATIONS)
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), left=left, destinations=(_DISCORD, _NTFY, slack)
    )

    await dispatcher.dispatch(ev.SendsFailedAlert(notification_destination=_NTFY, node_id=_NODE_ID))

    assert [destinations for _, destinations in left.notifications] == [(slack,)]


@pytest.mark.asyncio
async def test_two_alike_operations_destinations_the_second_refusing_alert_the_first_alone() -> (
    None
):
    left = _Left()
    second_ntfy = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS, ordinal=2)
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), left=left, destinations=(_NTFY, second_ntfy)
    )

    await dispatcher.dispatch(
        ev.SendsFailedAlert(notification_destination=second_ntfy, node_id=_NODE_ID)
    )

    assert [destinations for _, destinations in left.notifications] == [(_NTFY,)]


@pytest.mark.asyncio
async def test_the_one_operations_destination_refusing_is_alerted_in_the_log_alone() -> None:
    logger, left = FakeLogger(), _Left()
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), left=left, logger=logger, destinations=(_NTFY,)
    )

    await dispatcher.dispatch(ev.SendsFailedAlert(notification_destination=_NTFY, node_id=_NODE_ID))

    assert ([line.level for line in logger.lines], left.notifications[0][1]) == (["warning"], ())


@pytest.mark.asyncio
async def test_a_dispatch_suspends_nothing_so_an_iteration_cut_after_it_left_its_notification() -> (
    None
):
    left, callbacks_run = _Left(), list[str]()
    asyncio.get_running_loop().call_soon(callbacks_run.append, "a callback the dispatch let run")

    await _dispatcher(InMemoryNodeMetricStore(), left=left).dispatch(_COMPLETED)

    community = ONE_DESTINATION_PER_AUDIENCE[0]
    assert (left.notifications, callbacks_run) == ([(_COMPLETED_NOTIFICATION, (community,))], [])


@pytest.mark.asyncio
async def test_a_notification_whose_audience_has_no_destination_is_left_for_none() -> None:
    left = _Left()

    await _dispatcher(InMemoryNodeMetricStore(), left=left, destinations=(_NTFY,)).dispatch(
        _COMPLETED
    )

    assert left.notifications == [(_COMPLETED_NOTIFICATION, ())]
