"""Catalog 0016 renames ``source_variants.contact_point`` to ``server``
(2026-12-09-coined-terms.md, appendix A, block 20)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_observation_store import (
    SqliteSourceObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.variants import source_content_hash
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.json_object_text import JsonObjectText
from p2pwatch.domain.source import (
    SourceKey,
    SourceObservation,
    SourceReading,
    SourceRole,
    SourceServer,
)
from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.adapters.driven.persistence_sqlite.older_catalog import catalog_scope_at
from tests.support.catalog_rows import insert_file, insert_source

_A, _USER, _SERVER = "a" * 32, "1f2e" * 8, "176.103.48.36:4184"


def _variant_at_15(path: Path) -> dict[str, Any]:
    """The one source variant of a catalog at 15, queued on ``_SERVER``, its ``content_hash``
    the writer's."""
    columns = (
        FileKey(network=Network.ED2K, native_id=_A).file_id,
        SourceKey(network=Network.ED2K, native_id=_USER).source_id,
        "AnimuseeFMR",
        None,
        "queued",
        _SERVER,
        None,
        "{}",
        "n1",
    )
    with catalog_scope_at(path, version=15) as connection:
        insert_file(connection, native_id=_A)
        insert_source(connection, user_hash=_USER)
        connection.execute(
            "INSERT INTO source_variants (file_id, source_id, name, software, role, contact_point,"
            " connectable, raw_metadata, node_id, content_hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*columns, source_content_hash(columns)),
        )
        [variant] = rows(connection, sql="SELECT * FROM source_variants")
    return variant


def _renamed(variant: dict[str, Any]) -> dict[str, Any]:
    return {
        "server" if column == "contact_point" else column: value
        for column, value in variant.items()
    }


def test_0016_renames_contact_point_to_server_and_keeps_its_value(tmp_path: Path) -> None:
    variant = _variant_at_15(tmp_path / "catalog.db")

    with catalog_scope_at(tmp_path / "catalog.db", version=16) as connection:
        assert rows(connection, sql="PRAGMA user_version") == [{"user_version": 16}]
        columns = rows(connection, sql="SELECT name FROM pragma_table_info('source_variants')")
        assert {"server", "contact_point"} & {column["name"] for column in columns} == {"server"}
        assert rows(connection, sql="SELECT * FROM source_variants") == [_renamed(variant)]


def test_the_same_reading_recorded_after_0016_finds_its_variant(tmp_path: Path) -> None:
    variant = _variant_at_15(tmp_path / "catalog.db")
    reading = SourceReading(
        source=SourceKey(network=Network.ED2K, native_id=_USER),
        source_name="AnimuseeFMR",
        software=None,
        role=SourceRole.QUEUED,
        server=SourceServer(network=Network.ED2K, address=_SERVER),
        connectable=None,
        raw_metadata=JsonObjectText(text="{}"),
        session_received_bytes=7,
    )
    source_observation = SourceObservation(
        file=FileKey(network=Network.ED2K, native_id=_A),
        reading=reading,
        role=SourceRole.QUEUED,
        observed_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        node_id=NodeId("n1"),
    )

    with catalog_scope_at(tmp_path / "catalog.db", version=16) as connection:
        SqliteSourceObservationStore(connection).record_source_observations([source_observation])
        assert rows(connection, sql="SELECT * FROM source_variants") == [_renamed(variant)]
        assert rows(connection, sql="SELECT variant_id FROM source_observations") == [
            {"variant_id": variant["variant_id"]}
        ]
