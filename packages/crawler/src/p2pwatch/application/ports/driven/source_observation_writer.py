"""``SourceObservationWriter``: our downloads' sources as observations
(2026-10-13-append-only-source-points.md, D4); synchronous, as the catalog's ports."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from p2pwatch.domain.source import SourceObservation


class SourceObservationWriter(ABC):
    """Writes the observations of our downloads' sources."""

    @abstractmethod
    def record_source_observations(self, source_observations: Sequence[SourceObservation]) -> None:
        """Writes ``source_observations`` (D4) in one transaction."""
