"""``SqliteSourceObservationStore``: each node's source observations in the catalog
(2026-10-13-append-only-source-points.md, D4, D5)."""

import sqlite3
from collections.abc import Sequence
from datetime import datetime

from p2pwatch.adapters.driven.persistence_sqlite.errors import (
    wrap_sqlite_errors,
    wrap_stored_value_errors,
)
from p2pwatch.adapters.driven.persistence_sqlite.immediate_transaction import immediate_transaction
from p2pwatch.adapters.driven.persistence_sqlite.micros import instant_to_micros, micros_to_instant
from p2pwatch.adapters.driven.persistence_sqlite.named_row import NamedRow
from p2pwatch.adapters.driven.persistence_sqlite.variants import source_content_hash
from p2pwatch.application.ports.driven.source_observation_reader import SourceObservationReader
from p2pwatch.application.ports.driven.source_observation_writer import SourceObservationWriter
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.source import (
    LatestSourceObservation,
    SourceKey,
    SourceObservation,
    SourceReading,
    SourceRole,
)

# The source's latest observation in the window. Without an identity, a source is its name among the
# variants without one (D4). One seek per variant, never a walk of the observations.
# The unary + keeps the planner off idx_source_variants_node_id, which holds all this node's rows.
_LATEST_SOURCE_OBSERVATION = """
SELECT v.role, o.observed_at_micros, o.session_received_bytes
FROM source_variants AS v
INNER JOIN source_observations AS o ON v.variant_id = o.variant_id
WHERE
    v.file_id = :file_id
    AND v.source_id IS :source_id
    AND (:source_id IS NOT NULL OR v.name = :source_name)
    AND +v.node_id = :node_id
    AND o.observed_at_micros = (
        SELECT MAX(p.observed_at_micros) FROM source_observations AS p
        WHERE p.variant_id = v.variant_id
            AND p.observed_at_micros >= :since AND p.observed_at_micros < :before
    )
ORDER BY o.observed_at_micros DESC
LIMIT 1
"""

_INSERT_SOURCE = """
INSERT INTO sources (source_id, network, native_id) VALUES (?, ?, ?)
ON CONFLICT DO NOTHING
"""

_INSERT_VARIANT = """
INSERT INTO source_variants (
    file_id, source_id, name, software, role, contact_point, connectable, raw_metadata,
    node_id, content_hash
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (content_hash) DO NOTHING
"""

# Not OR IGNORE: the domain refuses a negative session_received_bytes, and its CHECK stays loud.
_INSERT_SOURCE_OBSERVATION = """
INSERT INTO source_observations (variant_id, observed_at_micros, session_received_bytes)
SELECT variant_id, ?, ? FROM source_variants WHERE content_hash = ?
ON CONFLICT (variant_id, observed_at_micros) DO NOTHING
"""

# Each variant's latest observation before the round, one seek each (D5's reason);
# + as in _LATEST_SOURCE_OBSERVATION.
_EARLIER_SOURCE_OBSERVATIONS = """
SELECT v.role, o.observed_at_micros, o.session_received_bytes
FROM source_variants AS v
INNER JOIN source_observations AS o ON v.variant_id = o.variant_id
WHERE
    v.source_id = :source_id
    AND +v.node_id = :node_id
    AND o.observed_at_micros = (
        SELECT MAX(p.observed_at_micros) FROM source_observations AS p
        WHERE p.variant_id = v.variant_id AND p.observed_at_micros < :before
    )
"""

_HAS_SOURCE_OBSERVATIONS_BEFORE = """
SELECT EXISTS (
    SELECT 1 FROM source_variants AS v
    INNER JOIN source_observations AS o ON v.variant_id = o.variant_id
    WHERE v.node_id = ? AND o.observed_at_micros < ?
) AS has_source_observations
"""


class SqliteSourceObservationStore(SourceObservationWriter, SourceObservationReader):
    """SQLite implementation of the source observations' ports."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def record_source_observations(self, source_observations: Sequence[SourceObservation]) -> None:
        """ONE transaction."""
        with wrap_sqlite_errors(), immediate_transaction(self._connection):
            for source_observation in source_observations:
                self._record(source_observation)

    def _record(self, source_observation: SourceObservation) -> None:
        """Writes the observation's variant and the observation."""
        reading = source_observation.reading
        variant = _variant_columns(source_observation)
        variant_content_hash = source_content_hash(variant)
        if reading.source is not None:
            source = reading.source
            self._connection.execute(
                _INSERT_SOURCE, (source.source_id, source.network, source.native_id)
            )
        self._connection.execute(_INSERT_VARIANT, (*variant, variant_content_hash))
        self._connection.execute(
            _INSERT_SOURCE_OBSERVATION,
            (
                instant_to_micros(source_observation.observed_at),
                reading.session_received_bytes,
                variant_content_hash,
            ),
        )

    def read_latest_source_observation(
        self,
        file: FileKey,
        *,
        reading: SourceReading,
        since: datetime,
        before: datetime,
        node_id: NodeId,
    ) -> LatestSourceObservation | None:
        """The latest observation of ``reading``'s source on ``file`` from ``since`` to
        ``before``."""
        with wrap_sqlite_errors():
            row = self._connection.execute(
                _LATEST_SOURCE_OBSERVATION,
                {
                    "file_id": file.file_id,
                    "source_id": None if reading.source is None else reading.source.source_id,
                    "source_name": reading.source_name,
                    "node_id": node_id,
                    "since": instant_to_micros(since),
                    "before": instant_to_micros(before),
                },
            ).fetchone()
        return None if row is None else _latest_source_observation(row)

    def read_earlier_source_observations(
        self, source: SourceKey, *, before: datetime, node_id: NodeId
    ) -> tuple[LatestSourceObservation, ...]:
        """The latest observation of each of ``source``'s variants that has one before
        ``before``."""
        with wrap_sqlite_errors():
            rows = self._connection.execute(
                _EARLIER_SOURCE_OBSERVATIONS,
                {
                    "source_id": source.source_id,
                    "node_id": node_id,
                    "before": instant_to_micros(before),
                },
            ).fetchall()
        return tuple(_latest_source_observation(row) for row in rows)

    def has_source_observations_before(self, before: datetime, *, node_id: NodeId) -> bool:
        """Whether ``node_id`` has an observation made before ``before``."""
        with wrap_sqlite_errors():
            row = self._connection.execute(
                _HAS_SOURCE_OBSERVATIONS_BEFORE, (node_id, instant_to_micros(before))
            ).fetchone()
        return bool(row["has_source_observations"])


@wrap_stored_value_errors()
def _latest_source_observation(row: NamedRow) -> LatestSourceObservation:
    return LatestSourceObservation(
        role=SourceRole(row["role"]),
        observed_at=micros_to_instant(row["observed_at_micros"]),
        session_received_bytes=row["session_received_bytes"],
    )


def _variant_columns(
    source_observation: SourceObservation,
) -> tuple[bytes | str | bool | None, ...]:
    """The variant's columns in table order, ``raw_metadata`` its canonical JSON text."""
    reading = source_observation.reading
    return (
        source_observation.file.file_id,
        None if reading.source is None else reading.source.source_id,
        reading.source_name,
        reading.software,
        source_observation.role.value,
        None if reading.contact_point is None else reading.contact_point.server,
        reading.connectable,
        reading.raw_metadata.text,
        source_observation.node_id,
    )
