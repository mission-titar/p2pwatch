from datetime import UTC, datetime, timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.domain.download.disk_space import DISK_SPACE_LOW, download_disk_dependency
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.observability.events import (
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
    DiskSpaceLowAlert,
    WorksHealthyAgain,
    WorksStillFailing,
)
from p2pwatch.domain.observability.notification import Notification, RelayedLogLine
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.status_reading import CLIENT_UNREACHABLE, client_dependency
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.application.steps.observability_dispatcher import ObservabilityOverFakes

pytestmark = pytest.mark.asyncio

_NODE_ID = NodeId("titar-node-1")
_UNREACHABLE = RelayedLogLine(
    message="amuled unreachable for 2 min",
    detail="impact: no search, no download",
    severity=Severity.WARNING,
    node_id=_NODE_ID,
)
_REACHABLE_AGAIN = RelayedLogLine(
    message="amuled reachable again", severity=Severity.INFO, node_id=_NODE_ID
)


class _AmuleHealth:
    """The node's health over the aMule client, its log, the alerts it dispatches and keeps open."""

    def __init__(self) -> None:
        self.logger = FakeLogger()
        self.observability = ObservabilityOverFakes()
        self.open_alerts = InMemoryOpenAlertStore()
        self.time = FakeTime()
        self.amule = client_dependency(ClientName("amuled"), node_id=_NODE_ID)
        self.node_health = NodeHealth(
            logger=self.logger,
            observability_dispatcher=self.observability.dispatcher,
            open_alert_writer=self.open_alerts,
            wall_clock=self.time.wall,
        )

    async def check(self, *, detected: bool, times: int) -> None:
        for _ in range(times):
            await self.node_health.record(on=self.amule, rule=CLIENT_UNREACHABLE, detected=detected)

    def alerts(self) -> list[Notification]:
        return [notification for _, notification in self.observability.notifications]

    def messages(self) -> list[str]:
        return [n.message for n in self.alerts() if isinstance(n, RelayedLogLine)]


_AMULED = ClientName("amuled")
_UNREACHABLE_ALERT = HealthAlert(
    when_failing=ClientUnreachableAlert(
        client_name=_AMULED, unreachable_for_seconds=120.0, node_id=_NODE_ID
    ),
    when_healthy_again=ClientUnreachableAlertEnded(client_name=_AMULED, node_id=_NODE_ID),
)
# The supervisor's alert on the aMule client left unrepaired.
_UNREPAIRED = HealthAlert(
    when_failing=WorksStillFailing(
        object_name="client amuled",
        works=("search 'keroro' amuled ed2k",),
        rebuilds=3,
        node_id=_NODE_ID,
    ),
    when_healthy_again=WorksHealthyAgain(object_name="client amuled", node_id=_NODE_ID),
)
_TWO_CLIENTS = (ClientName("amuled"), ClientName("amuled 2"))
_FLOOR = 10 * 2**30
_STILL_FAILING = "client amuled: search 'keroro' amuled ed2k still failing after 3 rebuilds"
_HEALTHY_AGAIN = "client amuled: every work healthy again"


async def test_the_client_turning_failing_is_logged_as_one_warning() -> None:
    amule_health = _AmuleHealth()
    await amule_health.check(detected=True, times=3)
    assert amule_health.logger.lines == [
        LoggedLine(level="warning", message="client amuled, unreachable: healthy to failing")
    ]


async def test_the_client_turning_healthy_again_is_logged_as_one_info_line() -> None:
    amule_health = _AmuleHealth()
    await amule_health.check(detected=True, times=3)
    await amule_health.check(detected=False, times=3)
    assert amule_health.logger.lines[1:] == [
        LoggedLine(level="info", message="client amuled, unreachable: failing to healthy")
    ]


async def test_the_client_turning_failing_then_healthy_again_sends_its_alert_then_its_end() -> None:
    amule_health = _AmuleHealth()
    await amule_health.check(detected=True, times=3)
    await amule_health.check(detected=False, times=3)
    assert amule_health.alerts() == [_UNREACHABLE, _REACHABLE_AGAIN]


async def test_the_client_healthy_from_its_first_checks_logs_and_sends_nothing() -> None:
    amule_health = _AmuleHealth()
    await amule_health.check(detected=False, times=3)
    assert amule_health.logger.lines == []
    assert amule_health.alerts() == []


async def test_a_check_that_changes_nothing_is_neither_logged_nor_alerted() -> None:
    amule_health = _AmuleHealth()
    await amule_health.check(detected=False, times=2)
    assert amule_health.logger.lines == []
    assert amule_health.alerts() == []


async def test_nothing_is_awaited_between_a_rule_turning_failing_and_its_alert() -> None:
    # The rule is already failing once its alert is left: a turn cut between would lose it.
    amule_health = _AmuleHealth()
    await amule_health.check(detected=True, times=2)
    amule_health.observability.watch_for_a_suspension()

    await amule_health.check(detected=True, times=1)

    assert amule_health.alerts() == [_UNREACHABLE]
    assert amule_health.observability.suspended_before_each_leave == [False]


async def test_the_download_disks_of_two_clients_both_low_keep_an_alert_each() -> None:
    amule_health = _AmuleHealth()
    for client_name in _TWO_CLIENTS:
        disk = download_disk_dependency(client_name, min_free_bytes=_FLOOR, node_id=_NODE_ID)
        await amule_health.node_health.record(on=disk, rule=DISK_SPACE_LOW, detected=True)
    open_alerts = amule_health.open_alerts.read_open_alerts()
    assert [open_alert.alert.when_failing for open_alert in open_alerts] == [
        DiskSpaceLowAlert(client_name=client_name, min_free_bytes=_FLOOR, node_id=_NODE_ID)
        for client_name in _TWO_CLIENTS
    ]


async def test_an_alert_opened_dispatches_its_opening() -> None:
    amule_health = _AmuleHealth()
    await amule_health.node_health.open_alert(_UNREPAIRED)
    assert amule_health.messages() == [_STILL_FAILING]


async def test_an_alert_opened_again_while_open_dispatches_nothing_more() -> None:
    amule_health = _AmuleHealth()
    await amule_health.node_health.open_alert(_UNREPAIRED)
    await amule_health.node_health.open_alert(_UNREPAIRED)
    assert amule_health.messages() == [_STILL_FAILING]


async def test_an_alert_ended_dispatches_the_end_of_the_one_opened() -> None:
    amule_health = _AmuleHealth()
    await amule_health.node_health.open_alert(_UNREPAIRED)
    await amule_health.node_health.end_alert(_UNREPAIRED)
    assert amule_health.messages() == [_STILL_FAILING, _HEALTHY_AGAIN]


async def test_an_alert_ended_again_once_ended_dispatches_nothing_more() -> None:
    amule_health = _AmuleHealth()
    await amule_health.node_health.open_alert(_UNREPAIRED)
    await amule_health.node_health.end_alert(_UNREPAIRED)
    await amule_health.node_health.end_alert(_UNREPAIRED)
    assert amule_health.messages() == [_STILL_FAILING, _HEALTHY_AGAIN]


async def test_an_alert_ended_opens_again_with_its_opening() -> None:
    amule_health = _AmuleHealth()
    await amule_health.node_health.open_alert(_UNREPAIRED)
    await amule_health.node_health.end_alert(_UNREPAIRED)
    await amule_health.node_health.open_alert(_UNREPAIRED)
    assert amule_health.messages() == [_STILL_FAILING, _HEALTHY_AGAIN, _STILL_FAILING]


async def test_an_alert_opened_is_set_open_after_the_ones_opened_before() -> None:
    amule_health = _AmuleHealth()
    await amule_health.check(detected=True, times=3)
    await amule_health.node_health.open_alert(_UNREPAIRED)
    open_alerts = amule_health.open_alerts.read_open_alerts()
    assert [open_alert.alert for open_alert in open_alerts] == [_UNREACHABLE_ALERT, _UNREPAIRED]


async def test_an_alert_ended_is_set_open_no_more() -> None:
    amule_health = _AmuleHealth()
    await amule_health.node_health.open_alert(_UNREPAIRED)
    await amule_health.check(detected=True, times=3)
    await amule_health.check(detected=False, times=3)
    open_alerts = amule_health.open_alerts.read_open_alerts()
    assert [open_alert.alert for open_alert in open_alerts] == [_UNREPAIRED]


async def test_an_alert_opened_is_set_open_since_the_wall_clock_s_instant_at_its_opening() -> None:
    amule_health = _AmuleHealth()
    amule_health.time.advance(timedelta(minutes=2))
    await amule_health.node_health.open_alert(_UNREPAIRED)
    assert amule_health.open_alerts.read_open_alerts() == (
        OpenAlert(alert=_UNREPAIRED, opened_at=datetime(2026, 6, 12, 0, 2, tzinfo=UTC)),
    )


async def test_an_alert_opened_again_while_open_keeps_the_instant_of_its_first_opening() -> None:
    amule_health = _AmuleHealth()
    amule_health.time.advance(timedelta(minutes=2))
    await amule_health.node_health.open_alert(_UNREPAIRED)
    amule_health.time.advance(timedelta(minutes=2))
    await amule_health.node_health.open_alert(_UNREPAIRED)
    assert amule_health.open_alerts.read_open_alerts() == (
        OpenAlert(alert=_UNREPAIRED, opened_at=datetime(2026, 6, 12, 0, 2, tzinfo=UTC)),
    )
