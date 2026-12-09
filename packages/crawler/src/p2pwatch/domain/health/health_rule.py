"""How a dependency's latest checks decide its health."""

from dataclasses import dataclass
from enum import Enum


class HealthState(Enum):
    """A dependency's state of health, as one rule sees it: healthy at first."""

    HEALTHY = "healthy"
    FAILING = "failing"


@dataclass(kw_only=True, frozen=True)
class HealthRule:
    """A rule judging a dependency's health from its latest checks, such as "aMule does not answer":
    failing once detected 3 times in a row, healthy again once not detected 3 times in a row."""

    name: str
    in_a_row: int

    def __post_init__(self) -> None:
        if self.in_a_row < 1:
            raise ValueError(f"{self.name!r} needs at least 1 check in a row")

    def state_after(
        self, latest_detected: tuple[bool, ...], *, previous: HealthState
    ) -> HealthState:
        """The state once the newest check is counted: ``latest_detected`` says, for each latest
        check, oldest first, whether the rule detected its case."""
        latest = latest_detected[-self.in_a_row :]
        if len(latest) < self.in_a_row:
            return previous
        if all(latest):
            return HealthState.FAILING
        return previous if any(latest) else HealthState.HEALTHY
