"""D4's writer on a real catalog (2026-10-13-append-only-source-points.md, block 10's
criteria)."""

import dataclasses
import hashlib
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.errors import PersistenceError
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_observation_store import (
    SqliteSourceObservationStore,
)
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.json_object_text import JsonObjectText
from p2pwatch.domain.source import (
    ContactPoint,
    SourceKey,
    SourceObservation,
    SourceReading,
    SourceRole,
)
from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import catalog_scope
from tests.support.catalog_rows import insert_file

_FILE = FileKey(network=Network.ED2K, native_id="a" * 32)
_KEY = SourceKey(network=Network.ED2K, native_id="1f2e" * 8)
_T0 = datetime(2026, 10, 13, 20, 0, tzinfo=UTC)
_T0_US = int(_T0.timestamp()) * 1_000_000
_POLL = timedelta(seconds=30)
_NODE_ID = NodeId("n1")
_Q, _S = SourceRole.QUEUED, SourceRole.SENDING


def _reading(role: SourceRole | None = _Q, *, counter: int = 0) -> SourceReading:
    return SourceReading(
        source=_KEY,
        source_name="AnimuseeFMR",
        software="emule 0.50a",
        role=role,
        contact_point=None,
        connectable=None,
        raw_metadata=JsonObjectText(text="{}"),
        session_received_bytes=counter,
    )


def _source_observation(
    role: SourceRole = _Q, *, counter: int = 0, index: int = 0, node_id: NodeId = _NODE_ID
) -> SourceObservation:
    """An observation of ``_FILE`` with its reading's role, ``index`` reads after ``_T0``."""
    return SourceObservation(
        file=_FILE,
        reading=_reading(role, counter=counter),
        role=role,
        observed_at=_T0 + index * _POLL,
        node_id=node_id,
    )


@pytest.fixture
def catalog(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with catalog_scope(tmp_path / "catalog.db") as connection:
        insert_file(connection, native_id=_FILE.native_id)
        yield connection


@pytest.fixture
def source_observation_store(catalog: sqlite3.Connection) -> SqliteSourceObservationStore:
    return SqliteSourceObservationStore(catalog)


def _source_observations(catalog: sqlite3.Connection) -> list[dict[str, Any]]:
    """``role``, ``observed_at_micros`` and ``session_received_bytes`` in time order."""
    return rows(
        catalog,
        sql="SELECT v.role, o.observed_at_micros, o.session_received_bytes"
        " FROM source_observations AS o JOIN source_variants AS v USING (variant_id)"
        " ORDER BY o.observed_at_micros, v.node_id",
    )


def _source_observation_row(
    role: str, *, observed_at_micros: int, session_received_bytes: int
) -> dict[str, Any]:
    return {
        "role": role,
        "observed_at_micros": observed_at_micros,
        "session_received_bytes": session_received_bytes,
    }


def _variants(catalog: sqlite3.Connection) -> int:
    [count] = rows(catalog, sql="SELECT COUNT(*) AS variant_count FROM source_variants")
    variant_count: int = count["variant_count"]
    return variant_count


def _source_count(catalog: sqlite3.Connection) -> int:
    [count] = rows(catalog, sql="SELECT COUNT(*) AS source_count FROM sources")
    source_count: int = count["source_count"]
    return source_count


def _seconds(seconds: float) -> int:
    return _T0_US + int(seconds * 1_000_000)


def test_three_reads_of_one_source_leave_one_variant_and_three_observations(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    source_observations = [
        _source_observation(counter=counter, index=index) for index, counter in enumerate((5, 5, 9))
    ]
    source_observation_store.record_source_observations(source_observations)
    assert _variants(catalog) == 1
    assert _source_observations(catalog) == [
        _source_observation_row("queued", observed_at_micros=_T0_US, session_received_bytes=5),
        _source_observation_row(
            "queued", observed_at_micros=_seconds(30), session_received_bytes=5
        ),
        _source_observation_row(
            "queued", observed_at_micros=_seconds(60), session_received_bytes=9
        ),
    ]


def test_a_change_of_role_leaves_two_variants(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    source_observation_store.record_source_observations(
        [_source_observation(), _source_observation(_S, index=1), _source_observation(index=2)]
    )
    assert _variants(catalog) == 2
    assert [source_observation["role"] for source_observation in _source_observations(catalog)] == [
        "queued",
        "sending",
        "queued",
    ]


def test_an_observation_is_written_with_its_role_a_carried_one_included(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    source_observation_store.record_source_observations(
        [
            SourceObservation(
                file=_FILE, reading=_reading(None), role=_Q, observed_at=_T0, node_id=NodeId("n1")
            )
        ]
    )
    assert _source_observations(catalog) == [
        _source_observation_row("queued", observed_at_micros=_T0_US, session_received_bytes=0)
    ]


def test_an_observation_without_identity_writes_its_variant_and_no_source(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    reading = dataclasses.replace(_reading(), source=None)
    source_observation_store.record_source_observations(
        [
            SourceObservation(
                file=_FILE, reading=reading, role=_Q, observed_at=_T0, node_id=NodeId("n1")
            )
        ]
    )
    variants = rows(catalog, sql="SELECT source_id, name FROM source_variants")
    assert variants == [{"source_id": None, "name": "AnimuseeFMR"}]
    assert _source_count(catalog) == 0


def test_the_same_read_written_twice_leaves_the_observations_unchanged(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    source_observation_store.record_source_observations(
        [_source_observation(counter=5), _source_observation(counter=5, index=1)]
    )
    source_observations = _source_observations(catalog)
    source_observation_store.record_source_observations([_source_observation(counter=5, index=1)])
    assert _source_observations(catalog) == source_observations


def test_another_nodes_identical_reading_is_its_own_variant(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    source_observation_store.record_source_observations(
        [_source_observation(node_id=NodeId("n2")), _source_observation()]
    )
    assert _variants(catalog) == 2
    assert len(_source_observations(catalog)) == 2
    assert rows(catalog, sql="SELECT node_id FROM source_variants ORDER BY variant_id") == [
        {"node_id": "n2"},
        {"node_id": "n1"},
    ]


def test_the_variant_and_the_source_are_written_as_d2_states(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    reading = dataclasses.replace(
        _reading(),
        contact_point=ContactPoint(network=Network.ED2K, server="176.103.48.36:4184"),
        connectable=True,
        raw_metadata=JsonObjectText.from_object(
            {
                "source_origin": "kad",
                "protocol_extensions": ["a", "b"],
                "shared_files_browsable": True,
                "ecid": 7,
                "client_mod_name": None,
            }
        ),
    )
    source_observation_store.record_source_observations(
        [
            SourceObservation(
                file=_FILE, reading=reading, role=_Q, observed_at=_T0, node_id=NodeId("n1")
            )
        ]
    )
    raw_metadata = (
        '{"client_mod_name": null, "ecid": 7, "protocol_extensions": ["a", "b"],'
        ' "shared_files_browsable": true, "source_origin": "kad"}'
    )
    columns: list[object] = [_FILE.file_id.hex(), _KEY.source_id.hex(), "AnimuseeFMR"]
    columns += ["emule 0.50a", "queued", "176.103.48.36:4184", True, raw_metadata, "n1"]
    canonical = json.dumps(columns, ensure_ascii=False, separators=(",", ":")).encode()
    assert rows(
        catalog,
        sql="SELECT file_id, source_id, name, software, role, contact_point, connectable,"
        " raw_metadata, node_id, content_hash FROM source_variants",
    ) == [
        {
            "file_id": _FILE.file_id,
            "source_id": _KEY.source_id,
            "name": "AnimuseeFMR",
            "software": "emule 0.50a",
            "role": "queued",
            "contact_point": "176.103.48.36:4184",
            "connectable": 1,
            "raw_metadata": raw_metadata,
            "node_id": "n1",
            "content_hash": hashlib.blake2b(canonical, digest_size=16).digest(),
        }
    ]
    assert rows(catalog, sql="SELECT * FROM sources") == [
        {"source_id": _KEY.source_id, "network": "ed2k", "native_id": _KEY.native_id}
    ]


def test_a_failed_write_rolls_back_the_whole_call(
    *, source_observation_store: SqliteSourceObservationStore, catalog: sqlite3.Connection
) -> None:
    unknown = FileKey(network=Network.ED2K, native_id="d" * 32)
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        source_observation_store.record_source_observations(
            [
                SourceObservation(
                    file=unknown, reading=_reading(), role=_Q, observed_at=_T0, node_id=NodeId("n1")
                )
            ]
        )
    assert _source_count(catalog) == 0
    assert not catalog.in_transaction
