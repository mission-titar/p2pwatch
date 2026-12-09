from collections.abc import Sequence
from datetime import datetime

from p2pwatch.application.ports.driven.source_observation_reader import SourceObservationReader
from p2pwatch.application.ports.driven.source_observation_writer import SourceObservationWriter
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.source import (
    LatestSourceObservation,
    SourceKey,
    SourceObservation,
    SourceReading,
)
from p2pwatch.domain.store_error import StoreError


class FakeSourceObservationStore(SourceObservationWriter, SourceObservationReader):
    """Keeps each observation ``record_source_observations`` writes in ``recorded``; raises
    ``StoreError`` for an observation of a hash in ``fail_for``. ``latest`` answers
    ``read_latest_source_observation``, each call noted in ``latest_asked``; ``history`` answers
    ``read_earlier_source_observations`` per source, no observation by default, and ``baseline``
    answers ``has_source_observations_before``, each call noted in ``baselines``, the first
    ``baseline_failures`` raising ``StoreError``."""

    def __init__(
        self,
        *,
        fail_for: set[str] | None = None,
        latest: LatestSourceObservation | None = None,
        history: dict[SourceKey, tuple[LatestSourceObservation, ...]] | None = None,
        baseline: bool = True,
        baseline_failures: int = 0,
    ) -> None:
        self.recorded: list[SourceObservation] = []
        self.latest_asked: list[tuple[str, SourceReading, datetime, datetime]] = []
        self.asked: list[tuple[SourceKey, datetime]] = []
        self.baselines: list[datetime] = []
        self.node_ids: set[NodeId] = set()  # every read's and every observation's
        self._fail_for = fail_for or set()
        self._latest = latest
        self._history = history or {}
        self._baseline = baseline
        self._baseline_failures = baseline_failures

    def record_source_observations(self, source_observations: Sequence[SourceObservation]) -> None:
        self.node_ids.update(
            source_observation.node_id for source_observation in source_observations
        )
        if any(
            source_observation.file.native_id in self._fail_for
            for source_observation in source_observations
        ):
            raise StoreError("record_source_observations failed")
        self.recorded += source_observations

    def read_latest_source_observation(
        self,
        file: FileKey,
        *,
        reading: SourceReading,
        since: datetime,
        before: datetime,
        node_id: NodeId,
    ) -> LatestSourceObservation | None:
        self.node_ids.add(node_id)
        self.latest_asked.append((file.native_id, reading, since, before))
        return self._latest

    def read_earlier_source_observations(
        self, source: SourceKey, *, before: datetime, node_id: NodeId
    ) -> tuple[LatestSourceObservation, ...]:
        self.node_ids.add(node_id)
        self.asked.append((source, before))
        return self._history.get(source, ())

    def has_source_observations_before(self, before: datetime, *, node_id: NodeId) -> bool:
        self.node_ids.add(node_id)
        self.baselines.append(before)
        if len(self.baselines) <= self._baseline_failures:
            raise StoreError("has_source_observations_before failed")
        return self._baseline
