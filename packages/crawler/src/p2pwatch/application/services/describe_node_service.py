"""Describes the node from the state local.db holds, its downloads' sizes the catalog holds and
the alerts its health keeps open."""

from p2pwatch.application.ports.driven.catalog_file_reader import CatalogFileReader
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
        catalog_file_reader: CatalogFileReader,
        download_enabled: bool,
    ) -> None:
        self._node_state_reader = node_state_reader
        self._open_alert_reader = open_alert_reader
        self._catalog_file_reader = catalog_file_reader
        self._download_enabled = download_enabled

    def describe_node(self) -> NodeDescription:
        node_state = self._node_state_reader.read_node_state()
        return NodeDescription(
            node_state=node_state,
            open_alerts=self._open_alert_reader.read_open_alerts(),
            size_bytes_by_file=self._catalog_file_reader.read_file_sizes(
                [download.file for download in node_state.downloads]
            ),
            download_enabled=self._download_enabled,
        )
