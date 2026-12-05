"""The notifier's works as the node builds them: one per service, one send's timeout and the margin
their time limit; a service that never answers holds no other's sends, and a notifier meeting a bug
at every send has each service's work send on, a minute apart, alerted on its own bugs."""

from collections.abc import Sequence
from datetime import timedelta

from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.notification_sending import notification_sending
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.notification import RelayedLogLine
from p2pwatch.domain.observability.notification_sends import (
    local_database_dependency,
    notification_service_dependencies,
)
from p2pwatch.domain.observability.notification_service import Audience, NotificationService
from p2pwatch.domain.observability.severity import Severity
from tests.fakes.adapters.driven.fake_hanging_notifier import FakeHangingNotifier
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_notification_outbox_store import FakeNotificationOutboxStore
from tests.fakes.adapters.driven.fake_notifier import ONE_SERVICE_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_raising_notifier import FakeRaisingNotifier
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.support.application.steps.node_health import build_node_health
from tests.support.application.steps.observability_dispatcher import ObservabilityOverFakes
from tests.support.virtual_time import VirtualLoop

_COMMUNITY, _OPERATIONS = ONE_SERVICE_PER_AUDIENCE
_ONLINE = RelayedLogLine(message="🟢 node online", severity=Severity.INFO, node_id=NodeId("n1"))


def _outbox(store: FakeNotificationOutboxStore | None = None) -> NotificationOutbox:
    store = store or FakeNotificationOutboxStore()
    return NotificationOutbox(
        writer=store,
        reader=store,
        services=ONE_SERVICE_PER_AUDIENCE,
        waker=FakeWaker(),
        logger=FakeLogger(),
    )


def _sender(
    service: NotificationService, *, outbox: NotificationOutbox, notifier: Notifier
) -> NotificationSender:
    return NotificationSender(
        service=service,
        outbox=outbox,
        notifier=notifier,
        notification_timeout_seconds=5.0,
        node_health=build_node_health(),
        service_dependencies=notification_service_dependencies(
            ONE_SERVICE_PER_AUDIENCE, node_id=NodeId("n1")
        ),
        local_database=local_database_dependency(node_id=NodeId("n1")),
        logger=FakeLogger(),
    )


def _sending(*, outbox: NotificationOutbox, notifier: Notifier) -> Sequence[SupervisedWork]:
    """Each service's work, sending ``outbox``'s entries through ``notifier``."""
    senders = [_sender(s, outbox=outbox, notifier=notifier) for s in ONE_SERVICE_PER_AUDIENCE]
    return notification_sending(senders, notification_timeout_seconds=5.0)


def _supervise_until(
    loop: VirtualLoop,
    *works: SupervisedWork,
    seconds: float,
    node_health: NodeHealth | None = None,
) -> None:
    """Takes the turns of ``works`` on ``loop`` until the shutdown requested at ``seconds``, their
    alerts opened through ``node_health``."""
    run_state = FakeRunStateStore()
    loop.call_later(seconds, run_state.set_shutdown_requested)
    supervisor = Supervisor(
        works=works,
        run_state_reader=run_state,
        monotonic_clock=FakeLoopMonotonicClock(loop),
        node_health=node_health or build_node_health(),
        node_id=NodeId("n1"),
        logger=FakeLogger(),
    )
    loop.run_until_complete(supervisor.supervise(arm_shutdown_bound=lambda: None))


def test_each_service_s_sending_is_a_work_of_its_own_one_send_s_timeout_and_the_margin() -> None:
    outbox, notifier = _outbox(), FakeNotifier()
    senders = [_sender(s, outbox=outbox, notifier=notifier) for s in ONE_SERVICE_PER_AUDIENCE]

    works = notification_sending(senders, notification_timeout_seconds=5.0)

    assert works == [
        SupervisedWork(work=sender, time_limit=timedelta(minutes=5, seconds=5))
        for sender in senders
    ]


def test_a_service_past_its_timeout_at_every_send_holds_none_of_another_service_s_entries(
    virtual_loop: VirtualLoop,
) -> None:
    outbox, notifier = _outbox(), FakeNotifier()
    for _ in range(10):  # 50 s of sends past their 5 s timeout, one after the other
        outbox.leave(_ONLINE, services=[_COMMUNITY])
    outbox.leave(_ONLINE, services=[_OPERATIONS])
    works = notification_sending(
        [
            _sender(_COMMUNITY, outbox=outbox, notifier=FakeHangingNotifier()),
            _sender(_OPERATIONS, outbox=outbox, notifier=notifier),
        ],
        notification_timeout_seconds=5.0,
    )

    _supervise_until(virtual_loop, *works, seconds=1.0)

    assert notifier.calls == [(Audience.OPERATIONS, _ONLINE)]


def test_a_notifier_meeting_a_bug_at_every_send_has_each_service_send_on_a_minute_apart(
    virtual_loop: VirtualLoop,
) -> None:
    raising = FakeRaisingNotifier(RuntimeError("an embed apprise cannot build"))
    store = FakeNotificationOutboxStore()
    outbox = _outbox(store)
    for _ in range(30):
        outbox.leave(_ONLINE, services=ONE_SERVICE_PER_AUDIENCE)

    _supervise_until(virtual_loop, *_sending(outbox=outbox, notifier=raising), seconds=1470.0)

    # A send that met a bug removes its entry: 25 of each service's 30, at 0 s then a minute apart.
    assert (raising.sends, len(store.read_pending_notifications())) == (50, 10)


def test_one_service_meeting_a_bug_at_every_send_alerts_on_its_own_work_alone(
    virtual_loop: VirtualLoop,
) -> None:
    outbox, observability = _outbox(), ObservabilityOverFakes()
    for _ in range(20):
        outbox.leave(_ONLINE, services=[_OPERATIONS])
    raising = FakeRaisingNotifier(RuntimeError("an embed apprise cannot build"))

    _supervise_until(
        virtual_loop,
        *_sending(outbox=outbox, notifier=raising),
        seconds=1470.0,
        node_health=build_node_health(observability_dispatcher=observability.dispatcher),
    )

    # The operations' work alone meets bugs, the community's never turning: one alert, kept open.
    notifications = [notification for _, notification in observability.notifications]
    assert [(n.message, n.detail) for n in notifications if isinstance(n, RelayedLogLine)] == [
        (
            "notification sending fake operations: a bug at each of its last 3 turns",
            "cause: a bug in p2pwatch, its trace in the log",
        )
    ]
