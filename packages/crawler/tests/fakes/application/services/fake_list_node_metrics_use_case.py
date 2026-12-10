from p2pwatch.application.ports.driving.list_node_metrics_use_case import (
    ListNodeMetricsUseCase,
    NodeMetricListing,
)


class FakeListNodeMetricsUseCase(ListNodeMetricsUseCase):
    """Lists the node metrics it is given."""

    def __init__(self, node_metric_listing: NodeMetricListing) -> None:
        self._node_metric_listing = node_metric_listing

    def list_node_metrics(self) -> NodeMetricListing:
        return self._node_metric_listing
