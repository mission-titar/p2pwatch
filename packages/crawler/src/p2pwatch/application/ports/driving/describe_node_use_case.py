"""``DescribeNodeUseCase``: describes the node, for its page."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.node_state import NodeState


@dataclass(kw_only=True, frozen=True)
class NodeDescription:
    node_state: NodeState
    open_alerts: tuple[OpenAlert, ...]
    download_enabled: bool  # off, no download round applies an action on a download


class DescribeNodeUseCase(ABC):
    """Describes the node, from any thread."""

    @abstractmethod
    def describe_node(self) -> NodeDescription:
        """The node's identity, its tracked downloads, its search backoffs and its alerts open."""
