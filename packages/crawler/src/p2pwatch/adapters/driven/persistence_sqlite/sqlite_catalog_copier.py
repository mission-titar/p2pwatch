"""``CatalogCopier`` over SQLite: idempotent copy of N ``catalog.db`` into a single output.

A check pass first refuses a source at another schema version, holding a value the node would not
write, or a row its keys do not derive (values-at-the-boundary spec, D9), before the output is
opened: a refused merge writes nothing.

Mechanism (merge spec §3/§4): the output is created/opened via ``catalog`` (the catalog
migrations, NO duplicated DDL). For each source: we ``ATTACH`` it (outside a transaction),
then INSIDE an explicit transaction (``BEGIN``…``COMMIT``, best-effort ``ROLLBACK`` on error)
we copy its tables in **FK order** (identities first), then ``COMMIT`` and ``DETACH``. A half-copied
source is never committed, the sources before it stay, and a new output no source entered is
removed; a failed merge is re-run safely.

Idempotence (spec §4):
- ``files`` (global content PK) → ``ON CONFLICT DO NOTHING`` (first observation
  wins); NEVER ``OR REPLACE`` (= DELETE + INSERT → collides with the append-only trigger).
- ``observation_variants`` → ``ON CONFLICT DO NOTHING`` on its ``content_hash`` (the output
  numbers its own ``variant_id``), then ``observations`` mapped to the output's variant by
  ``content_hash``, ``ON CONFLICT DO NOTHING`` on their full key (stage 1, D4).
- ``match_decisions`` (LOCAL ``id``, no global meaning) → explicit columns WITHOUT ``id`` (the
  DB reassigns the ``id``) + dedup by **full natural key** via ``WHERE NOT EXISTS``,
  comparisons with the ``IS`` operator (not ``=``) because some columns are nullable
  (``NULL = NULL`` is false in SQL → re-insertion → not idempotent; ``NULL IS NULL`` is
  true). Re-merging = no-op (each source row already has its exact twin).
- ``sources``, ``source_variants`` and ``source_observations`` as ``files``,
  ``observation_variants`` and ``observations`` (2026-10-13-append-only-source-points.md, D7).

The SQL lives in **Python constants** (consistent with ``sqlite_observation_store.py``; no
new ``.sql`` for sqlfluff to lint). A source is attached read-only: a merge never writes to it, not
even the pending ``-wal`` of a copy taken from a running node.
"""

import logging
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path, PurePath

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    SqliteDatabaseConnector,
    read_only_uri,
)
from p2pwatch.adapters.driven.persistence_sqlite.variants import (
    content_hash_by_position,
    file_id,
    source_content_hash_by_position,
    source_id,
)
from p2pwatch.application.ports.driven.catalog_copier import CatalogCopier
from p2pwatch.domain.catalog_copy_error import CatalogCopyError, PartialCopyError
from p2pwatch.domain.file_key import Network
from p2pwatch.domain.held_database_error import HeldDatabaseError
from p2pwatch.domain.identifiers import SourceId
from p2pwatch.domain.json_object_text import JsonObjectText
from p2pwatch.domain.matching.validation import has_control_character
from p2pwatch.domain.out_of_space_error import OutOfSpaceError
from p2pwatch.domain.refused_database_error import RefusedDatabaseError

_logger = logging.getLogger(__name__)

# Attach alias of the current source (one at a time → we stay at 1 attached DB
# whatever N, well under the SQLITE_MAX_ATTACHED cap of 10, spec §8).
_SRC = "src"

# --- Content-identity tables: ON CONFLICT DO NOTHING, explicit columns (no SELECT *). ---
# Never OR IGNORE, which also drops a row a CHECK or a NOT NULL refuses. WHERE true parts the
# SELECT from the upsert, which SQLite would otherwise read as a join's ON.

_COPY_FILES = (
    f"INSERT INTO main.files (file_id, network, native_id, size_bytes) "
    f"SELECT file_id, network, native_id, size_bytes FROM {_SRC}.files WHERE true "
    "ON CONFLICT DO NOTHING"
)


_VARIANT_COLUMNS = (
    "file_id, filename, duration_seconds, bitrate_kbps, raw_metadata, keyword, node_id,"
    " content_hash"
)

_COPY_VARIANTS = (
    f"INSERT INTO main.observation_variants ({_VARIANT_COLUMNS}) "
    f"SELECT {_VARIANT_COLUMNS} FROM {_SRC}.observation_variants WHERE true ORDER BY variant_id "
    "ON CONFLICT DO NOTHING"
)

_COPY_OBSERVATIONS = f"""
INSERT INTO main.observations (variant_id, observed_at_micros, source_count)
SELECT d.variant_id, o.observed_at_micros, o.source_count
FROM {_SRC}.observations AS o
JOIN {_SRC}.observation_variants AS s ON s.variant_id = o.variant_id
JOIN main.observation_variants AS d ON d.content_hash = s.content_hash
WHERE true
ON CONFLICT DO NOTHING
"""

# DISTINCT drops the source's own twins, which NOT EXISTS against the destination cannot see.
_COPY_MATCH_DECISIONS = f"""
INSERT INTO main.match_decisions (file_id, target_id, rule_name, tier, decided_at_micros, node_id)
SELECT DISTINCT file_id, target_id, rule_name, tier, decided_at_micros, node_id
FROM {_SRC}.match_decisions AS s
WHERE NOT EXISTS (
    SELECT 1 FROM main.match_decisions AS d
    WHERE d.file_id IS s.file_id
      AND d.target_id IS s.target_id
      AND d.rule_name IS s.rule_name
      AND d.tier IS s.tier
      AND d.decided_at_micros IS s.decided_at_micros
      AND d.node_id IS s.node_id
)
"""

_COPY_SOURCES = (
    f"INSERT INTO main.sources (source_id, network, native_id) "
    f"SELECT source_id, network, native_id FROM {_SRC}.sources WHERE true ON CONFLICT DO NOTHING"
)

_SOURCE_VARIANT_COLUMNS = (
    "file_id, source_id, name, software, role, contact_point, connectable, raw_metadata,"
    " node_id, content_hash"
)

_COPY_SOURCE_VARIANTS = (
    f"INSERT INTO main.source_variants ({_SOURCE_VARIANT_COLUMNS}) "
    f"SELECT {_SOURCE_VARIANT_COLUMNS} FROM {_SRC}.source_variants WHERE true ORDER BY variant_id "
    "ON CONFLICT DO NOTHING"
)

_COPY_SOURCE_OBSERVATIONS = f"""
INSERT INTO main.source_observations
    (variant_id, observed_at_micros, session_received_bytes)
SELECT d.variant_id, o.observed_at_micros, o.session_received_bytes
FROM {_SRC}.source_observations AS o
JOIN {_SRC}.source_variants AS s ON s.variant_id = o.variant_id
JOIN main.source_variants AS d ON d.content_hash = s.content_hash
WHERE true
ON CONFLICT DO NOTHING
"""

# MANDATORY FK order (spec §4.3): the identities (files) BEFORE the journals that reference them.
# Each statement named by the table it fills, so that a failure says where.
_COPY_STATEMENTS = (
    ("files", _COPY_FILES),
    ("observation_variants", _COPY_VARIANTS),
    ("observations", _COPY_OBSERVATIONS),
    ("match_decisions", _COPY_MATCH_DECISIONS),
    ("sources", _COPY_SOURCES),
    ("source_variants", _COPY_SOURCE_VARIANTS),
    ("source_observations", _COPY_SOURCE_OBSERVATIONS),
)

# --- The check pass: SQL over the attached source, through the functions it registers. ---

# Every column declared TEXT, checked first: a function handed a text that is not UTF-8 fails
# before its body runs, so the content checks receive valid text only.
_SELECT_TEXT_COLUMNS = f"""
SELECT t.name AS table_name, c.name AS column_name
FROM {_SRC}.sqlite_schema AS t JOIN pragma_table_info(t.name, '{_SRC}') AS c
WHERE t.type = 'table' AND upper(c.type) = 'TEXT'
ORDER BY t.name, c.cid
"""

_SELECT_KEY_COLUMNS = f"SELECT name FROM pragma_table_info(?, '{_SRC}') WHERE pk > 0 ORDER BY pk"

_NOT_UTF8 = "is not valid UTF-8"
_NOT_JSON_OBJECT_TEXT = "is not the canonical JSON text of an object"
_CONTROL = "holds a control character"
_NOT_DERIVED = "is not the id its network and native_id derive"
_NOT_HASHED = "is not the hash of its variant's values"

# Each id checked against the SQL function of its name. CASE, never AND, whose terms SQLite may
# reorder: file_id raises on an unknown network, which the destination's CHECK refuses at copy time.
_NOT_DERIVED_WHERE = (
    "CASE WHEN network IN ({networks}) THEN {column} IS NOT {column}(network, native_id) END"
)
_KNOWN_NETWORKS = ", ".join(f"'{network}'" for network in Network)
_OBSERVATION_VARIANT_HASH = (
    "content_hash(file_id, filename, duration_seconds, bitrate_kbps, raw_metadata, keyword,"
    " node_id)"
)
_SOURCE_VARIANT_HASH = (
    "source_content_hash(file_id, source_id, name, software, role, contact_point, connectable,"
    " raw_metadata, node_id)"
)


@dataclass(frozen=True, kw_only=True)
class _RowCheck:
    """Refuses a source holding a row of ``table`` where ``refused_where``, a test of its
    ``column``, holds; the refusal says ``problem`` of the column."""

    table: str
    column: str
    refused_where: str
    problem: str


_CONTENT_CHECKS = (
    _RowCheck(
        table="observation_variants",
        column="raw_metadata",
        refused_where="NOT is_json_object_text(raw_metadata)",
        problem=_NOT_JSON_OBJECT_TEXT,
    ),
    _RowCheck(
        table="source_variants",
        column="raw_metadata",
        refused_where="NOT is_json_object_text(raw_metadata)",
        problem=_NOT_JSON_OBJECT_TEXT,
    ),
    _RowCheck(
        table="match_decisions",
        column="target_id",
        refused_where="has_control_character(target_id)",
        problem=_CONTROL,
    ),
    _RowCheck(
        table="match_decisions",
        column="rule_name",
        refused_where="has_control_character(rule_name)",
        problem=_CONTROL,
    ),
    _RowCheck(
        table="files",
        column="file_id",
        refused_where=_NOT_DERIVED_WHERE.format(networks=_KNOWN_NETWORKS, column="file_id"),
        problem=_NOT_DERIVED,
    ),
    _RowCheck(
        table="sources",
        column="source_id",
        refused_where=_NOT_DERIVED_WHERE.format(networks=_KNOWN_NETWORKS, column="source_id"),
        problem=_NOT_DERIVED,
    ),
    _RowCheck(
        table="observation_variants",
        column="content_hash",
        refused_where=f"content_hash IS NOT {_OBSERVATION_VARIANT_HASH}",
        problem=_NOT_HASHED,
    ),
    _RowCheck(
        table="source_variants",
        column="content_hash",
        refused_where=f"content_hash IS NOT {_SOURCE_VARIANT_HASH}",
        problem=_NOT_HASHED,
    ),
)


class SqliteCatalogCopier(CatalogCopier):
    """Checks every source, then copies each through ``ATTACH``, one transaction per source."""

    def __init__(self, database_connector: SqliteDatabaseConnector) -> None:
        self._database_connector = database_connector

    def copy_catalogs(self, destination: PurePath, *, source_catalogs: Sequence[PurePath]) -> None:
        _check_catalogs(self._database_connector, source_catalogs=source_catalogs)
        _copy_catalogs(
            self._database_connector, destination=Path(destination), source_catalogs=source_catalogs
        )


def _copy_catalogs(
    database_connector: SqliteDatabaseConnector,
    *,
    destination: Path,
    source_catalogs: Sequence[PurePath],
) -> None:
    """Copies ``source_catalogs`` into ``destination``, idempotent.

    ``destination`` is opened via ``catalog``: a new file gets the schema + the triggers, an
    existing older catalog is first migrated in place, and the copy APPENDS (never a truncate).

    ``catalog``'s ``RefusedDatabaseError`` or ``OutOfSpaceError`` raises ``CatalogCopyError``,
    and so does the first source whose copy fails (a row the destination's schema refuses, FK…), a
    new ``destination`` then removed; a later one raises ``PartialCopyError``, naming the sources
    merged, which stay; a new ``destination`` it cannot remove is logged.
    """
    merged_catalogs: list[str] = []
    output = ExitStack()
    try:
        is_new = not destination.exists()
        connection = output.enter_context(database_connector.catalog(destination, exclusive=True))
    except OSError as error:
        raise CatalogCopyError(f"cannot open output {destination}: {error.strerror}") from error
    except HeldDatabaseError as error:
        raise CatalogCopyError(
            f"destination {destination} is held by another process: stop the node first"
        ) from error
    except RefusedDatabaseError as error:
        raise CatalogCopyError(f"cannot open output {destination}: {error.reason}") from error
    except OutOfSpaceError as error:
        raise CatalogCopyError(f"cannot open output {destination}: {error}") from error
    try:
        for source_catalog in source_catalogs:
            try:
                _copy_catalog(connection, source_catalog=source_catalog)
            except CatalogCopyError as error:
                if not merged_catalogs:
                    raise
                merged = ", ".join(merged_catalogs)
                raise PartialCopyError(
                    f"{error}; {destination} keeps the sources merged before it: {merged}"
                ) from error
            merged_catalogs.append(str(source_catalog))
            _logger.info("%s merged", source_catalog)
    finally:
        output.close()
        # Left behind, it would make the same command refuse to run again.
        if is_new and not merged_catalogs:
            _remove_new_output(destination)


def _remove_new_output(destination: Path) -> None:
    """Removes ``destination``'s files, logging each it cannot: the failure that left it stands."""
    for suffix in ("", "-wal", "-shm"):
        path = Path(f"{destination}{suffix}")
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            _logger.warning("%s, which no source entered, not removed: %s", path, error.strerror)


def _copy_catalog(connection: sqlite3.Connection, *, source_catalog: PurePath) -> None:
    """Attaches ``source_catalog``, copies its tables in ONE transaction, detaches.

    ``ATTACH``/``DETACH`` are OUTSIDE a transaction (SQLite refuses to attach inside an
    open transaction). The copy is wrapped by ``BEGIN``/``COMMIT``; an error
    triggers a best-effort ``ROLLBACK`` then a best-effort ``DETACH``, and propagates as
    ``CatalogCopyError``: the output keeps no partial copy of this source.
    """
    with _attached(connection, source_catalog=source_catalog):
        connection.execute("BEGIN")
        for table, statement in _COPY_STATEMENTS:
            _execute_or_roll_back(
                connection,
                statement=statement,
                failure=f"copy of {source_catalog} failed at {table}",
            )
        _execute_or_roll_back(
            connection, statement="COMMIT", failure=f"copy of {source_catalog} failed at the commit"
        )


def _execute_or_roll_back(connection: sqlite3.Connection, *, statement: str, failure: str) -> None:
    """Runs ``statement`` of a source's copy; an error rolls the copy back and raises
    ``CatalogCopyError``, ``failure`` then SQLite's message."""
    try:
        connection.execute(statement)
    except sqlite3.Error as error:
        with suppress(sqlite3.Error):
            connection.execute("ROLLBACK")
        raise CatalogCopyError(f"{failure}: {error}") from error


def _check_catalogs(
    database_connector: SqliteDatabaseConnector, *, source_catalogs: Sequence[PurePath]
) -> None:
    """Checks each source attached to a database in memory, before the output is opened."""
    expected_version = database_connector.catalog_version()
    with database_connector.in_memory() as connection:
        # Unmemoized: a check calls each once per row, so a memo would hold every row of the merge.
        connection.create_function("content_hash", 7, content_hash_by_position, deterministic=True)
        connection.create_function(
            "source_content_hash", 9, source_content_hash_by_position, deterministic=True
        )
        connection.create_function("file_id", 2, file_id, deterministic=True)
        connection.create_function("source_id", 2, _source_id_or_none, deterministic=True)
        connection.create_function("is_valid_utf8", 1, _is_valid_utf8, deterministic=True)
        connection.create_function(
            "is_json_object_text", 1, _is_json_object_text, deterministic=True
        )
        connection.create_function(
            "has_control_character", 1, has_control_character, deterministic=True
        )
        for source_catalog in source_catalogs:
            with _attached(connection, source_catalog=source_catalog):
                _check_catalog(
                    connection, source_catalog=source_catalog, expected_version=expected_version
                )


def _check_catalog(
    connection: sqlite3.Connection, *, source_catalog: PurePath, expected_version: int
) -> None:
    """Refuses ``source_catalog`` at another schema version (a merge never migrates a source),
    holding a value the node would not write, or a row its keys do not derive."""
    try:
        source_version = int(
            connection.execute(f"PRAGMA {_SRC}.user_version").fetchone()["user_version"]
        )
        if source_version != expected_version:
            raise CatalogCopyError(
                f"source catalog {source_catalog} has schema version {source_version}, "
                f"expected {expected_version} (the current schema); merge refuses an "
                "out-of-version catalog (it never migrates a source catalog in place)"
            )
        text_checks = [
            _RowCheck(
                table=row["table_name"],
                column=row["column_name"],
                refused_where=f"NOT is_valid_utf8(CAST({_quoted(row['column_name'])} AS BLOB))",
                problem=_NOT_UTF8,
            )
            for row in connection.execute(_SELECT_TEXT_COLUMNS)
        ]
        for check in (*text_checks, *_CONTENT_CHECKS):
            refused_row_key = _refused_row_key(
                connection, table=check.table, refused_where=check.refused_where
            )
            if refused_row_key is not None:
                raise CatalogCopyError(
                    f"source catalog {source_catalog} refused: {check.table}.{check.column}"
                    f" {check.problem}, first at {refused_row_key}"
                )
    except sqlite3.Error as error:
        raise CatalogCopyError(f"cannot check source catalog {source_catalog}: {error}") from error


def _refused_row_key(
    connection: sqlite3.Connection, *, table: str, refused_where: str
) -> str | None:
    """The key of the first row of ``table`` where ``refused_where`` holds, else ``None``."""
    key_columns = [row["name"] for row in connection.execute(_SELECT_KEY_COLUMNS, (table,))]
    key_columns = key_columns or ["rowid"]
    keys = ", ".join(f"quote({_quoted(name)}) AS {_quoted(name)}" for name in key_columns)
    refused_row = connection.execute(
        f"SELECT {keys} FROM {_SRC}.{_quoted(table)} WHERE {refused_where} LIMIT 1"
    ).fetchone()
    if refused_row is None:
        return None
    return ", ".join(f"{name} {refused_row[name]}" for name in key_columns)


def _quoted(name: str) -> str:
    """``name`` as an SQL identifier, whatever it holds: the source names its own tables."""
    return '"' + name.replace('"', '""') + '"'


def _source_id_or_none(network: str, native_id: str) -> SourceId | None:  # noqa: PLR0917
    """``source_id``, or ``None`` where ``SourceKey`` refuses the key, so that the check names the
    row."""
    try:
        return source_id(network, native_id)
    except ValueError:
        return None


def _is_valid_utf8(encoded: bytes | None) -> bool:
    """Whether ``encoded`` decodes as UTF-8, strictly: it then holds no surrogate either."""
    try:
        (encoded or b"").decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _is_json_object_text(text: str) -> bool:
    """Whether ``text`` is a ``JsonObjectText``'s: the canonical text of a JSON object."""
    try:
        JsonObjectText(text=text)
    except ValueError:
        return False
    return True


@contextmanager
def _attached(connection: sqlite3.Connection, *, source_catalog: PurePath) -> Iterator[None]:
    """``source_catalog`` attached read-only for the block, outside any transaction, detached
    best-effort."""
    try:
        source_uri = read_only_uri(Path(source_catalog).resolve())
        connection.execute(f"ATTACH DATABASE ? AS {_SRC}", (source_uri,))
    except sqlite3.Error as error:
        raise CatalogCopyError(f"cannot attach source catalog {source_catalog}: {error}") from error
    try:
        yield
    finally:
        with suppress(sqlite3.Error):
            connection.execute(f"DETACH DATABASE {_SRC}")
