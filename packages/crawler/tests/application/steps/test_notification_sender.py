"""The notifier's job, one per destination: each iteration sends the oldest notification left for
its destination within the notification timeout and removes it, a refusal or a timeout a failed
send recorded on its destination's dependency, any other error a bug of the iteration; a
cancelled send keeps its entry. At the shutdown, every destination's is sent at once."""

import asyncio
from collections.abc import Mapping

import pytest

from p2pwatch.adapters.driven.asyncio_pending_notification_store import (
    AsyncioPendingNotificationStore,
)
from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.adapters.driven.observability.observability_event_dispatcher import (
    ObservabilityEventDispatcher,
)
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.notification_sender import NotificationSender, empty_the_outbox
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.events import (
    SendsFailedAlert,
    SendsFailedAlertEnded,
    TargetTitle,
)
from p2pwatch.domain.observability.notification import CompletedDownload, RelayedLogLine
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.observability.notification_sends import (
    NotificationRefusedError,
    PendingNotification,
    notification_destination_dependencies,
)
from p2pwatch.domain.observability.policy import plan_observability
from p2pwatch.domain.observability.severity import Severity
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_held_notifier import FakeHeldNotifier
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_notifier import ONE_DESTINATION_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_raising_notifier import FakeRaisingNotifier
from tests.support.application.steps.node_health import build_node_health

pytestmark = pytest.mark.asyncio

_NODE_ID = NodeId("titar-node-1")
_COMPLETED = CompletedDownload(
    target_titles=(TargetTitle(target_id=TargetId("062A"), title="t"),),
    filename="Keroro 062.avi",
    node_id=_NODE_ID,
)
_ONLINE = RelayedLogLine(message="🟢 node online", severity=Severity.INFO, node_id=_NODE_ID)
# The fakes' one destination for the community, which ``_COMPLETED`` is left for.
_COMMUNITY = ONE_DESTINATION_PER_AUDIENCE[0]
_OPERATIONS = ONE_DESTINATION_PER_AUDIENCE[1]
_FAILED_SENDS = LoggedLine(
    level="warning", message="notifier fake community, sends failed: healthy to failing"
)


def _sender(
    notifier: Notifier,
    *,
    outbox: AsyncioPendingNotificationStore,
    destination: NotificationDestination = _COMMUNITY,
    logger: FakeLogger | None = None,
    timeout: float = 5.0,
    health_logger: FakeLogger | None = None,
) -> NotificationSender:
    return NotificationSender(
        destination=destination,
        pending_notification_reader=outbox,
        pending_notification_writer=outbox,
        notifier=notifier,
        notification_timeout_seconds=timeout,
        node_health=build_node_health(logger=health_logger),
        destination_dependencies=notification_destination_dependencies(
            notifier.destinations(), node_id=_NODE_ID
        ),
        logger=logger or FakeLogger(),
    )


def _sender_over(
    outbox: AsyncioPendingNotificationStore,
    *,
    notifier: Notifier,
    destination: NotificationDestination,
    node_health: NodeHealth,
    destination_dependencies: Mapping[NotificationDestination, ExternalDependency],
) -> NotificationSender:
    """A sender over ``outbox``, whose alerts ``node_health`` dispatches."""
    return NotificationSender(
        destination=destination,
        pending_notification_reader=outbox,
        pending_notification_writer=outbox,
        notifier=notifier,
        notification_timeout_seconds=5.0,
        node_health=node_health,
        destination_dependencies=destination_dependencies,
        logger=FakeLogger(),
    )


def _empty_outbox() -> AsyncioPendingNotificationStore:
    return AsyncioPendingNotificationStore()


def _completed_left(*, times: int = 1) -> AsyncioPendingNotificationStore:
    outbox = _empty_outbox()
    for _ in range(times):
        outbox.record_pending(_COMPLETED, destinations=[_COMMUNITY])
    return outbox


async def test_it_is_named_in_the_log_by_what_it_does_and_its_destination() -> None:
    sender = _sender(FakeNotifier(), outbox=_completed_left())

    assert str(sender) == "notification sending fake community"


async def test_its_wait_returns_once_a_notification_is_left() -> None:
    outbox = _empty_outbox()
    waiting = asyncio.create_task(_sender(FakeNotifier(), outbox=outbox).wait_for_next_iteration())
    for _ in range(3):
        await asyncio.sleep(0)  # noqa: TID251
    waited_while_empty = not waiting.done()

    outbox.record_pending(_COMPLETED, destinations=[_COMMUNITY])
    await asyncio.wait_for(waiting, 1.0)

    assert waited_while_empty


async def test_an_iteration_sends_its_destination_s_oldest_then_removes_it_another_s_kept() -> None:
    notifier, outbox = FakeNotifier(), _empty_outbox()
    outbox.record_pending(_ONLINE, destinations=[_OPERATIONS])
    outbox.record_pending(_COMPLETED, destinations=[_COMMUNITY])

    await _sender(notifier, outbox=outbox).run_once()

    assert notifier.calls == [(Audience.COMMUNITY, _COMPLETED)]
    assert (outbox.read_oldest(_COMMUNITY), outbox.read_oldest(_OPERATIONS)) == (
        None,
        PendingNotification(notification=_ONLINE, destination=_OPERATIONS),
    )


async def test_sends_that_worked_record_their_destination_s_sends_as_not_failed() -> None:
    health_logger, refusing = FakeLogger(), {_COMMUNITY}
    outbox = _completed_left(times=6)
    sender = _sender(FakeNotifier(refusing=refusing), outbox=outbox, health_logger=health_logger)
    for _ in range(3):
        await sender.run_once()
    refusing.clear()  # the fake reads it at each send

    await sender.send_what_is_left()

    assert health_logger.lines == [
        _FAILED_SENDS,
        LoggedLine(
            level="info", message="notifier fake community, sends failed: failing to healthy"
        ),
    ]


async def test_a_refused_send_is_a_failed_send_logged_in_one_line_and_removed() -> None:
    logger, health_logger, outbox = FakeLogger(), FakeLogger(), _completed_left(times=3)
    refusing = FakeRaisingNotifier(NotificationRefusedError("the service refused it (FAILURE)"))
    sender = _sender(refusing, outbox=outbox, logger=logger, health_logger=health_logger)

    await sender.send_what_is_left()

    refused = "notifier fake community: notification not sent: the service refused it (FAILURE)"
    assert logger.lines == [LoggedLine(level="warning", message=refused)] * 3
    assert health_logger.lines == [_FAILED_SENDS]
    assert outbox.read_oldest(_COMMUNITY) is None


async def test_a_send_past_its_timeout_is_a_failed_send_logged_in_one_line_and_removed() -> None:
    logger, health_logger, outbox = FakeLogger(), FakeLogger(), _completed_left(times=3)
    sender = _sender(
        FakeNotifier(hanging=[_COMMUNITY]),
        outbox=outbox,
        logger=logger,
        timeout=0.01,
        health_logger=health_logger,
    )

    await sender.send_what_is_left()

    past = "notifier fake community: notification not sent: past its timeout of 0.01 s"
    assert logger.lines == [LoggedLine(level="warning", message=past)] * 3
    assert health_logger.lines == [_FAILED_SENDS]
    assert outbox.read_oldest(_COMMUNITY) is None


async def test_any_other_exception_of_the_notifier_is_an_iteration_s_bug_its_entry_removed() -> (
    None
):
    health_logger, bug = FakeLogger(), RuntimeError("canal mort")
    outbox = _completed_left(times=3)
    sender = _sender(FakeRaisingNotifier(bug), outbox=outbox, health_logger=health_logger)

    for _ in range(3):
        with pytest.raises(RuntimeError) as raised:
            await sender.run_once()

    # A bug tells nothing of whether the destination takes the sends.
    assert (raised.value, health_logger.lines, outbox.read_oldest(_COMMUNITY)) == (bug, [], None)


async def test_a_timeout_error_the_notifier_raises_itself_is_a_bug_not_a_timeout() -> None:
    sender = _sender(FakeRaisingNotifier(TimeoutError("its own")), outbox=_completed_left())

    with pytest.raises(TimeoutError, match="its own"):
        await sender.run_once()


async def test_a_send_cancelled_mid_send_keeps_its_entry() -> None:
    notifier, outbox = FakeHeldNotifier(), _completed_left()
    iteration = asyncio.create_task(_sender(notifier, outbox=outbox).run_once())
    await asyncio.wait_for(notifier.reached.wait(), 1.0)

    iteration.cancel()
    with pytest.raises(asyncio.CancelledError):
        await iteration

    assert outbox.read_oldest(_COMMUNITY) == PendingNotification(
        notification=_COMPLETED, destination=_COMMUNITY
    )


async def test_an_iteration_with_nothing_left_sends_and_records_nothing() -> None:
    notifier, health_logger = FakeNotifier(), FakeLogger()
    sender = _sender(notifier, outbox=_empty_outbox(), health_logger=health_logger)

    for _ in range(3):  # three records would fail its destination's rule
        await sender.run_once()

    assert (notifier.calls, health_logger.lines) == ([], [])


async def test_what_is_left_for_each_destination_is_sent_a_bug_logged_with_its_trace() -> None:
    logger, bug = FakeLogger(), RuntimeError("an embed apprise cannot build")
    notifier = FakeRaisingNotifier(bug)
    outbox = _completed_left()
    outbox.record_pending(_ONLINE, destinations=[_OPERATIONS])

    await empty_the_outbox(
        [
            _sender(notifier, outbox=outbox, destination=destination, logger=logger)
            for destination in ONE_DESTINATION_PER_AUDIENCE
        ]
    )

    assert notifier.sends == 2
    assert logger.lines == [
        LoggedLine(level="error", message=f"bug in notification sending fake {audience}", error=bug)
        for audience in ("community", "operations")
    ]
    assert (outbox.read_oldest(_COMMUNITY), outbox.read_oldest(_OPERATIONS)) == (None, None)


async def test_emptying_the_outbox_sends_each_destination_s_at_once_one_held_holding_no_other() -> (
    None
):
    held, notifier, outbox = FakeHeldNotifier(), FakeNotifier(), _completed_left()
    outbox.record_pending(_ONLINE, destinations=[_OPERATIONS])
    emptying = asyncio.create_task(
        empty_the_outbox(
            [
                _sender(held, outbox=outbox, destination=_COMMUNITY),
                _sender(notifier, outbox=outbox, destination=_OPERATIONS),
            ]
        )
    )
    await asyncio.wait_for(held.reached.wait(), 1.0)
    for _ in range(3):
        await asyncio.sleep(0)  # noqa: TID251

    # Its community send still held, the operations' already went out.
    assert notifier.calls == [(Audience.OPERATIONS, _ONLINE)]
    emptying.cancel()


async def test_emptying_the_outbox_sends_what_a_send_left_for_a_destination_already_emptied() -> (
    None
):
    outbox, notifier = _empty_outbox(), FakeNotifier(refusing=[_COMMUNITY])
    # As the composition wires it: the alert a send opens is left in the outbox it sends from.
    dispatcher = ObservabilityEventDispatcher(
        logger=FakeLogger(),
        node_metric_writer=InMemoryNodeMetricStore(),
        pending_notification_writer=outbox,
        destinations=ONE_DESTINATION_PER_AUDIENCE,
    )
    node_health = build_node_health(event_dispatcher=dispatcher)
    dependencies = notification_destination_dependencies(
        ONE_DESTINATION_PER_AUDIENCE, node_id=_NODE_ID
    )
    senders = [
        _sender_over(
            outbox,
            notifier=notifier,
            destination=destination,
            node_health=node_health,
            destination_dependencies=dependencies,
        )
        for destination in (_OPERATIONS, _COMMUNITY)
    ]
    for _ in range(3):
        outbox.record_pending(_COMPLETED, destinations=[_COMMUNITY])

    await empty_the_outbox(senders)

    # The third community send refused opens its alert, once the operations' had none.
    refusal = SendsFailedAlert(notification_destination=_COMMUNITY, node_id=_NODE_ID)
    assert notifier.calls == [(Audience.OPERATIONS, plan_observability(refusal).notification)]


async def test_two_destinations_one_refusing_the_other_sent_once_the_refused_tried_once() -> None:
    refused = NotificationDestination(scheme="discord", audience=Audience.OPERATIONS)
    taking = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS)
    notifier, logger = FakeNotifier((refused, taking), refusing=[refused]), FakeLogger()
    outbox = _empty_outbox()
    outbox.record_pending(_ONLINE, destinations=[refused, taking])

    await empty_the_outbox(
        [
            _sender(notifier, outbox=outbox, destination=destination, logger=logger)
            for destination in (refused, taking)
        ]
    )

    assert notifier.calls == [(Audience.OPERATIONS, _ONLINE)]
    assert [line.message for line in logger.lines] == [
        "notifier discord operations: notification not sent: the service refused it (FAILURE)"
    ]
    assert (outbox.read_oldest(refused), outbox.read_oldest(taking)) == (None, None)


async def test_a_community_destination_refusing_is_alerted_then_ended() -> None:
    outbox, dispatch = _empty_outbox(), FakeEventDispatcher()
    node_health = build_node_health(event_dispatcher=dispatch)
    dependencies = notification_destination_dependencies(
        ONE_DESTINATION_PER_AUDIENCE, node_id=_NODE_ID
    )
    refusing, taking = (
        _sender_over(
            outbox,
            notifier=notifier,
            destination=_COMMUNITY,
            node_health=node_health,
            destination_dependencies=dependencies,
        )
        for notifier in (FakeNotifier(refusing=[_COMMUNITY]), FakeNotifier())
    )
    for sender, sends in ((refusing, 3), (taking, 9)):
        for _ in range(sends):
            outbox.record_pending(_COMPLETED, destinations=[_COMMUNITY])
        await sender.send_what_is_left()

    assert dispatch.events == [
        SendsFailedAlert(notification_destination=_COMMUNITY, node_id=_NODE_ID),
        SendsFailedAlertEnded(notification_destination=_COMMUNITY, node_id=_NODE_ID),
    ]


async def test_two_operations_destinations_one_refusing_its_alert_names_it() -> None:
    refused = NotificationDestination(scheme="discord", audience=Audience.OPERATIONS)
    taking = NotificationDestination(scheme="ntfy", audience=Audience.OPERATIONS)
    outbox, dispatch = _empty_outbox(), FakeEventDispatcher()
    sender = _sender_over(
        outbox,
        notifier=FakeNotifier((refused, taking), refusing=[refused]),
        destination=refused,
        node_health=build_node_health(event_dispatcher=dispatch),
        destination_dependencies=notification_destination_dependencies(
            (refused, taking), node_id=_NODE_ID
        ),
    )
    for _ in range(3):
        outbox.record_pending(_ONLINE, destinations=[refused])

    for _ in range(3):
        await sender.run_once()

    assert dispatch.events == [SendsFailedAlert(notification_destination=refused, node_id=_NODE_ID)]


async def test_the_one_operations_destination_refusing_every_send_makes_its_dependency_fail() -> (
    None
):
    outbox, dispatch, health_logger = _empty_outbox(), FakeEventDispatcher(), FakeLogger()
    sender = _sender_over(
        outbox,
        notifier=FakeNotifier(refusing=[_OPERATIONS]),
        destination=_OPERATIONS,
        node_health=build_node_health(event_dispatcher=dispatch, logger=health_logger),
        destination_dependencies=notification_destination_dependencies(
            ONE_DESTINATION_PER_AUDIENCE, node_id=_NODE_ID
        ),
    )
    for _ in range(3):
        outbox.record_pending(_ONLINE, destinations=[_OPERATIONS])

    await sender.send_what_is_left()

    assert health_logger.lines == [
        LoggedLine(
            level="warning", message="notifier fake operations, sends failed: healthy to failing"
        ),
    ]
    assert dispatch.events == [
        SendsFailedAlert(notification_destination=_OPERATIONS, node_id=_NODE_ID)
    ]
    assert outbox.read_oldest(_OPERATIONS) is None
