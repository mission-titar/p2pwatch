"""``DescribeHealth``: every alert open, whatever its kind."""

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.use_cases.describe_health import DescribeHealth
from p2pwatch.domain.health.open_alert import OpenAlert
from tests.support.domain.health_alerts import UNREACHABLE, UNREPAIRED


def _described_alerts(*open_alerts: OpenAlert) -> tuple[OpenAlert, ...]:
    open_alert_store = InMemoryOpenAlertStore()
    open_alert_store.set_open_alerts(open_alerts)
    return DescribeHealth(open_alert_store).describe_health().open_alerts


def test_an_outage_and_an_object_left_unrepaired_are_both_described() -> None:
    assert _described_alerts(UNREACHABLE, UNREPAIRED) == (UNREACHABLE, UNREPAIRED)


def test_no_alert_open_describes_none() -> None:
    assert _described_alerts() == ()
