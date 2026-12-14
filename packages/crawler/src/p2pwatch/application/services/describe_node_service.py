"""Describes the node from the state local.db holds and the alerts its health keeps open."""

from p2pwatch.application.ports.driven.node_state_reader import NodeStateReader
from p2pwatch.application.ports.driven.open_alert_reader import OpenAlertReader
from p2pwatch.application.ports.driving.describe_node_use_case import (
    DescribeNodeUseCase,
    NodeDescription,
)


class DescribeNodeService(DescribeNodeUseCase):
    def __init__(
        self,
        *,
        node_state_reader: NodeStateReader,
        open_alert_reader: OpenAlertReader,
        download_enabled: bool,
    ) -> None:
        self._node_state_reader = node_state_reader
        self._open_alert_reader = open_alert_reader
        self._download_enabled = download_enabled

    def describe_node(self) -> NodeDescription:
        return NodeDescription(
            node_state=self._node_state_reader.read_node_state(),
            open_alerts=self._open_alert_reader.read_open_alerts(),
            download_enabled=self._download_enabled,
        )
