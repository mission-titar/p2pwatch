"""``DescribeHealthUseCase``: describes the node's health, for ``/health``."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from p2pwatch.domain.health.open_alert import OpenAlert


@dataclass(kw_only=True, frozen=True)
class HealthDescription:
    open_alerts: tuple[OpenAlert, ...]  # the node is up while none


class DescribeHealthUseCase(ABC):
    """Describes the node's health, from any thread."""

    @abstractmethod
    def describe_health(self) -> HealthDescription:
        """Every alert open, whatever its kind: "amuled unreachable for 2 min" fails the node."""
