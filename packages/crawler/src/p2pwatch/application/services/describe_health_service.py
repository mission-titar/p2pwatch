"""Describes the node's health from the alerts open, each failing it."""

from p2pwatch.application.ports.driven.open_alert_reader import OpenAlertReader
from p2pwatch.application.ports.driving.describe_health_use_case import (
    DescribeHealthUseCase,
    HealthDescription,
)


class DescribeHealthService(DescribeHealthUseCase):
    def __init__(self, open_alert_reader: OpenAlertReader) -> None:
        self._open_alert_reader = open_alert_reader

    def describe_health(self) -> HealthDescription:
        return HealthDescription(open_alerts=self._open_alert_reader.read_open_alerts())
