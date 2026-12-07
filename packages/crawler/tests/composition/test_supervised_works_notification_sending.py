"""The notifier's works as the node builds them: one per service, one send's timeout and the margin
their time limit; a service that never answers holds no other's sends, and a notifier meeting a bug
at every send has each service's work send on, a minute apart, alerted on its own bugs."""

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import WorkBugsAlert
from p2pwatch.domain.observability.notification import RelayedLogLine
from p2pwatch.domain.observability.notification_service import Audience, NotificationService
from p2pwatch.domain.observability.severity import Severity
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_notifier import ONE_SERVICE_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_raising_notifier import FakeRaisingNotifier
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch
from tests.fakes.fake_amule_api import FakeAmuleApi
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    open_catalog,
    open_local,
)
from tests.support.application.steps.node_health import build_node_health
from tests.support.composition.supervised_works import (
    amule_api_client,
    build_supervised_works,
)
from tests.support.virtual_time import VirtualLoop

_COMMUNITY, _OPERATIONS = ONE_SERVICE_PER_AUDIENCE
_ONLINE = RelayedLogLine(message="🟢 node online", severity=Severity.INFO, node_id=NodeId("n1"))

type _Connections = tuple[sqlite3.Connection, sqlite3.Connection]


@pytest.fixture
def connections(tmp_path: Path) -> Iterator[_Connections]:
    catalog, local = open_catalog(tmp_path / "catalog.db"), open_local(tmp_path / "local.db")
    yield catalog, local
    catalog.close()
    local.close()


def _outbox() -> NotificationOutbox:
    return NotificationOutbox(waker=FakeWaker())


def _left(outbox: NotificationOutbox, *, service: NotificationService) -> int:
    """How many entries ``outbox`` holds for ``service``, taken out."""
    left = 0
    while (entry := outbox.oldest(service)) is not None:
        outbox.remove(entry)
        left += 1
    return left


def _sending(
    connections: _Connections, *, outbox: NotificationOutbox, notifier: Notifier
) -> list[SupervisedWork]:
    """Each service's work, sending ``outbox``'s entries through ``notifier``; no other work turns,
    so their client is never entered."""
    catalog, local = connections
    time = FakeTime()
    works = build_supervised_works(
        catalog,
        local_connection=local,
        amule_client=amule_api_client(FakeAmuleApi(), wall_clock=time.wall),
        wall_clock=time.wall,
        monotonic_clock=time.monotonic,
        outbox=outbox,
        notifier=notifier,
    )
    return [supervised for supervised in works if isinstance(supervised.work, NotificationSender)]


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
    loop.run_until_complete(supervisor.supervise())


def test_each_service_s_sending_is_a_work_of_its_own_one_send_s_timeout_and_the_margin(
    connections: _Connections,
) -> None:
    outbox, notifier = _outbox(), FakeNotifier()

    works = _sending(connections, outbox=outbox, notifier=notifier)

    assert [(str(supervised.work), supervised.time_limit) for supervised in works] == [
        (f"notification sending {service}", timedelta(minutes=5, seconds=5))
        for service in ONE_SERVICE_PER_AUDIENCE
    ]


def test_a_service_past_its_timeout_at_every_send_holds_none_of_another_service_s_entries(
    *, virtual_loop: VirtualLoop, connections: _Connections
) -> None:
    outbox, notifier = _outbox(), FakeNotifier(hanging=[_COMMUNITY])
    for _ in range(10):  # 50 s of sends past their 5 s timeout, one after the other
        outbox.leave(_ONLINE, services=[_COMMUNITY])
    outbox.leave(_ONLINE, services=[_OPERATIONS])
    works = _sending(connections, outbox=outbox, notifier=notifier)

    _supervise_until(virtual_loop, *works, seconds=1.0)

    assert notifier.calls == [(Audience.OPERATIONS, _ONLINE)]


def test_a_notifier_meeting_a_bug_at_every_send_has_each_service_send_on_a_minute_apart(
    *, virtual_loop: VirtualLoop, connections: _Connections
) -> None:
    raising = FakeRaisingNotifier(RuntimeError("an embed apprise cannot build"))
    outbox = _outbox()
    for _ in range(30):
        outbox.leave(_ONLINE, services=ONE_SERVICE_PER_AUDIENCE)

    works = _sending(connections, outbox=outbox, notifier=raising)
    _supervise_until(virtual_loop, *works, seconds=1470.0)

    # A send that met a bug removes its entry: 25 of each service's 30, at 0 s then a minute apart.
    left = [_left(outbox, service=service) for service in ONE_SERVICE_PER_AUDIENCE]
    assert (raising.sends, left) == (50, [5, 5])


def test_one_service_meeting_a_bug_at_every_send_alerts_on_its_own_work_alone(
    *, virtual_loop: VirtualLoop, connections: _Connections
) -> None:
    outbox, alert_dispatch = _outbox(), FakeEventDispatch()
    for _ in range(20):
        outbox.leave(_ONLINE, services=[_OPERATIONS])
    raising = FakeRaisingNotifier(RuntimeError("an embed apprise cannot build"))

    _supervise_until(
        virtual_loop,
        *_sending(connections, outbox=outbox, notifier=raising),
        seconds=1470.0,
        node_health=build_node_health(dispatch=alert_dispatch),
    )

    # The operations' work alone meets bugs, the community's never turning: one alert, kept open.
    assert alert_dispatch.events == [
        WorkBugsAlert(
            work_name="notification sending fake operations", in_a_row=3, node_id=NodeId("n1")
        )
    ]
