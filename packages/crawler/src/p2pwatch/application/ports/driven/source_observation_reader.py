"""``SourceObservationReader``: our downloads' sources as observations
(2026-10-13-append-only-source-points.md, D4, D5); synchronous, as the catalog's ports. Every
observation read is the ``node_id``'s the call gives."""

from abc import ABC, abstractmethod
from datetime import datetime

from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.source import LatestSourceObservation, SourceKey, SourceReading


class SourceObservationReader(ABC):
    """Reads the observations made before ``before``."""

    @abstractmethod
    def read_latest_source_observation(
        self,
        file: FileKey,
        *,
        reading: SourceReading,
        since: datetime,
        before: datetime,
        node_id: NodeId,
    ) -> LatestSourceObservation | None:
        """The latest observation of ``reading``'s source on ``file`` from ``since`` included to
        ``before`` excluded; a source without a user hash is its name among those without one."""

    @abstractmethod
    def read_earlier_source_observations(
        self, source: SourceKey, *, before: datetime, node_id: NodeId
    ) -> tuple[LatestSourceObservation, ...]:
        """The latest observation of each of ``source``'s variants that has one before
        ``before``."""

    @abstractmethod
    def has_source_observations_before(self, before: datetime, *, node_id: NodeId) -> bool:
        """Whether any observation was made before ``before``."""
