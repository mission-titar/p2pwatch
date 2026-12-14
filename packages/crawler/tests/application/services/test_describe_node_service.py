"""``DescribeNodeService``: the node's state, as local.db holds it, and the alerts kept open."""

from datetime import UTC, datetime, timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.ports.driving.describe_node_use_case import NodeDescription
from p2pwatch.application.services.describe_node_service import DescribeNodeService
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.node_state import NodeState
from tests.fakes.adapters.driven.fake_node_state_reader import FakeNodeStateReader
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.application.steps.node_health import build_node_health
from tests.support.domain.health_alerts import UNREACHABLE, WORK_BUGS

_NODE_STATE = NodeState(
    node_id=NodeId("node-1"),
    created_at=datetime(2026, 6, 1, tzinfo=UTC),
    downloads=(),
    backoff_state_by_key={},
)


def test_describing_the_node_returns_the_state_it_reads() -> None:
    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        open_alert_reader=InMemoryOpenAlertStore(),
        download_enabled=True,
    ).describe_node()

    assert description == NodeDescription(
        node_state=_NODE_STATE, open_alerts=(), download_enabled=True
    )


def test_describing_the_node_returns_the_alerts_its_health_keeps_open_since_each_opened() -> None:
    fake_time, open_alert_store = FakeTime(), InMemoryOpenAlertStore()
    node_health = build_node_health(open_alert_writer=open_alert_store, wall_clock=fake_time.wall)
    node_health.open_alert(UNREACHABLE.alert)
    fake_time.advance(timedelta(minutes=15))
    node_health.open_alert(WORK_BUGS.alert)

    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        open_alert_reader=open_alert_store,
        download_enabled=True,
    ).describe_node()

    opened_at = datetime(2026, 6, 12, tzinfo=UTC)
    assert description.open_alerts == (
        OpenAlert(alert=UNREACHABLE.alert, opened_at=opened_at),
        OpenAlert(alert=WORK_BUGS.alert, opened_at=opened_at + timedelta(minutes=15)),
    )


@pytest.mark.parametrize("download_enabled", [True, False], ids=["download-on", "download-off"])
def test_describing_the_node_says_whether_its_download_is_on(download_enabled: bool) -> None:
    description = DescribeNodeService(
        node_state_reader=FakeNodeStateReader(_NODE_STATE),
        open_alert_reader=InMemoryOpenAlertStore(),
        download_enabled=download_enabled,
    ).describe_node()

    assert description.download_enabled is download_enabled
