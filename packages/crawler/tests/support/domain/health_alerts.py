"""Alerts open as the tests set them: an outage's, and a work's bugs."""

from datetime import UTC, datetime

from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.observability.events import (
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
    WorkBugsAlert,
    WorkBugsAlertEnded,
)

_NODE_ID = NodeId("n1")
UNREACHABLE = OpenAlert(
    alert=HealthAlert(
        when_failing=ClientUnreachableAlert(
            client_name=ClientName("amuled"), unreachable_for_seconds=120.0, node_id=_NODE_ID
        ),
        when_healthy_again=ClientUnreachableAlertEnded(
            client_name=ClientName("amuled"), node_id=_NODE_ID
        ),
    ),
    opened_at=datetime(2026, 6, 12, 14, 2, tzinfo=UTC),
)
WORK_BUGS = OpenAlert(
    alert=HealthAlert(
        when_failing=WorkBugsAlert(work_name="status reading amuled", in_a_row=3, node_id=_NODE_ID),
        when_healthy_again=WorkBugsAlertEnded(
            work_name="status reading amuled", in_a_row=3, node_id=_NODE_ID
        ),
    ),
    opened_at=datetime(2026, 6, 12, 14, 17, 30, tzinfo=UTC),
)
