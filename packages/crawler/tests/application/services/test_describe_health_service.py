"""``DescribeHealthService``: every alert open, whatever its kind."""

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.services.describe_health_service import DescribeHealthService
from p2pwatch.domain.health.open_alert import OpenAlert
from tests.support.domain.health_alerts import UNREACHABLE, WORK_BUGS


def _described_alerts(*open_alerts: OpenAlert) -> tuple[OpenAlert, ...]:
    open_alert_store = InMemoryOpenAlertStore()
    open_alert_store.set_open_alerts(open_alerts)
    return DescribeHealthService(open_alert_store).describe_health().open_alerts


def test_an_outage_and_a_job_s_bugs_are_both_described() -> None:
    assert _described_alerts(UNREACHABLE, WORK_BUGS) == (UNREACHABLE, WORK_BUGS)


def test_no_alert_open_describes_none() -> None:
    assert _described_alerts() == ()
