"""The dispatch step: log + metrics always; a notification left for each destination of its
audience, for the notifier's job to send."""

import asyncio
from collections.abc import Sequence
from typing import Literal

import pytest

from p2pwatch.adapters.driven.asyncio_pending_notification_store import (
    AsyncioPendingNotificationStore,
)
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
    RelayedLogLine,
    TierRise,
)
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.notification_sends import PendingNotification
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


def _dispatcher(
    node_metric_store: InMemoryNodeMetricStore,
    *,
    outbox: AsyncioPendingNotificationStore | None = None,
    logger: FakeLogger | None = None,
    destinations: Sequence[NotificationDestination] = ONE_DESTINATION_PER_AUDIENCE,
) -> ObservabilityDispatcher:
    return ObservabilityDispatcher(
        logger=logger or FakeLogger(),
        node_metric_writer=node_metric_store,
        pending_notification_writer=outbox or AsyncioPendingNotificationStore(),
        destinations=destinations,
    )


def _oldest(
    outbox: AsyncioPendingNotificationStore, *destinations: NotificationDestination
) -> list[PendingNotification | None]:
    """The oldest notification pending for each of ``destinations``."""
    return [outbox.read_oldest(destination) for destination in destinations]


def _pending_for(
    outbox: AsyncioPendingNotificationStore, *destinations: NotificationDestination
) -> tuple[NotificationDestination, ...]:
    """Those of ``destinations`` a notification is pending for."""
    return tuple(entry.destination for entry in _oldest(outbox, *destinations) if entry)


@pytest.mark.asyncio
async def test_logs_and_writes_node_metrics_no_audience() -> None:
    node_metric_store, outbox = InMemoryNodeMetricStore(), AsyncioPendingNotificationStore()
    await _dispatcher(node_metric_store, outbox=outbox).dispatch(
        ev.ObservationRecorded(client_name=ClientName("amuled"), channel=Channel("ed2k"))
    )
    assert node_metric_store.read_samples() == (
        NodeMetricSample(
            node_metric=NodeCounter.OBSERVATIONS,
            labels=(("client", "amuled"), ("channel", "ed2k")),
            value=1.0,
        ),
    )
    # ObservationRecorded has no audience
    assert _oldest(outbox, *ONE_DESTINATION_PER_AUDIENCE) == [None, None]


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
    outbox = AsyncioPendingNotificationStore()
    await _dispatcher(InMemoryNodeMetricStore(), outbox=outbox).dispatch(
        ev.CrawlerStarted(download_enabled=True, node_id=_NODE_ID)
    )
    assert _oldest(outbox, *ONE_DESTINATION_PER_AUDIENCE) == [
        None,
        PendingNotification(
            notification=RelayedLogLine(
                message="🟢 node online (download on)",
                detail="alerts reset",
                severity=Severity.INFO,
                node_id=_NODE_ID,
            ),
            destination=ONE_DESTINATION_PER_AUDIENCE[1],
        ),
    ]


@pytest.mark.asyncio
async def test_logs_the_message_but_notifies_the_plans_notification() -> None:
    logger, outbox = FakeLogger(), AsyncioPendingNotificationStore()
    download = DecisionRecord(
        target_id=TargetId("062A"), rule_name="rule", tier=DecisionTier.DOWNLOAD
    )
    change = ev.DecisionChange(
        target_id=TargetId("062A"),
        title="Les demoiselles cambrioleuses",
        previous_decision=None,
        new_decision=download,
    )
    await _dispatcher(InMemoryNodeMetricStore(), outbox=outbox, logger=logger).dispatch(
        ev.DecisionsRecorded(
            file=FileKey(network=Network.ED2K, native_id="a" * 32),
            filename="Keroro 062.avi",
            size_bytes=1024,
            changes=(change,),
            node_id=_NODE_ID,
        )
    )
    assert logger.lines[-1].message.startswith("decisions for Keroro 062.avi")
    assert _oldest(outbox, *ONE_DESTINATION_PER_AUDIENCE) == [
        PendingNotification(
            notification=TierRise(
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
            destination=ONE_DESTINATION_PER_AUDIENCE[0],
        ),
        None,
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
    outbox = AsyncioPendingNotificationStore()
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), outbox=outbox, destinations=(_DISCORD, _NTFY, _SECOND_DISCORD)
    )

    await dispatcher.dispatch(_COMPLETED)

    assert _oldest(outbox, _DISCORD, _NTFY, _SECOND_DISCORD) == [
        PendingNotification(notification=_COMPLETED_NOTIFICATION, destination=_DISCORD),
        None,
        PendingNotification(notification=_COMPLETED_NOTIFICATION, destination=_SECOND_DISCORD),
    ]


@pytest.mark.asyncio
async def test_a_notification_is_left_for_every_destination_of_its_audience_but_one_skipped() -> (
    None
):
    outbox = AsyncioPendingNotificationStore()
    slack = NotificationDestination(scheme="slack", audience=Audience.OPERATIONS)
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), outbox=outbox, destinations=(_DISCORD, _NTFY, slack)
    )

    await dispatcher.dispatch(ev.SendsFailedAlert(notification_destination=_NTFY, node_id=_NODE_ID))

    assert _pending_for(outbox, _DISCORD, _NTFY, slack) == (slack,)


@pytest.mark.asyncio
async def test_two_alike_operations_destinations_the_second_refusing_alert_the_first_alone() -> (
    None
):
    outbox = AsyncioPendingNotificationStore()
    second_ntfy = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS, ordinal=2)
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), outbox=outbox, destinations=(_NTFY, second_ntfy)
    )

    await dispatcher.dispatch(
        ev.SendsFailedAlert(notification_destination=second_ntfy, node_id=_NODE_ID)
    )

    assert _pending_for(outbox, _NTFY, second_ntfy) == (_NTFY,)


@pytest.mark.asyncio
async def test_the_one_operations_destination_refusing_is_alerted_in_the_log_alone() -> None:
    logger, outbox = FakeLogger(), AsyncioPendingNotificationStore()
    dispatcher = _dispatcher(
        InMemoryNodeMetricStore(), outbox=outbox, logger=logger, destinations=(_NTFY,)
    )

    await dispatcher.dispatch(ev.SendsFailedAlert(notification_destination=_NTFY, node_id=_NODE_ID))

    assert ([line.level for line in logger.lines], _pending_for(outbox, _NTFY)) == (["warning"], ())


@pytest.mark.asyncio
async def test_a_dispatch_suspends_nothing_so_an_iteration_cut_after_it_left_its_notification() -> (
    None
):
    outbox, callbacks_run = AsyncioPendingNotificationStore(), list[str]()
    asyncio.get_running_loop().call_soon(callbacks_run.append, "a callback the dispatch let run")

    await _dispatcher(InMemoryNodeMetricStore(), outbox=outbox).dispatch(_COMPLETED)

    community = ONE_DESTINATION_PER_AUDIENCE[0]
    left = PendingNotification(notification=_COMPLETED_NOTIFICATION, destination=community)
    assert (outbox.read_oldest(community), callbacks_run) == (left, [])


@pytest.mark.asyncio
async def test_a_notification_whose_audience_has_no_destination_is_left_for_none() -> None:
    outbox = AsyncioPendingNotificationStore()

    await _dispatcher(InMemoryNodeMetricStore(), outbox=outbox, destinations=(_NTFY,)).dispatch(
        _COMPLETED
    )

    assert _pending_for(outbox, _DISCORD, _NTFY) == ()
