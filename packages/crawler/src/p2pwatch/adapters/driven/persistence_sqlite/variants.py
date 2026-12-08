"""The variants' ``content_hash``, and the SQL functions the catalog migrations and merge call.

Changing what ``content_hash`` hashes changes every stored hash: a released catalog needs a
migration.
"""

import hashlib
import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from functools import _lru_cache_wrapper, lru_cache
from typing import Any, Protocol

from p2pwatch.adapters.driven.persistence_sqlite import micros
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import FileId, SourceId
from p2pwatch.domain.observation import fold_raw_metadata
from p2pwatch.domain.source import SourceKey


def content_hash(
    *,
    file_ref: str | bytes,
    filename: str,
    duration_seconds: int | None,
    bitrate_kbps: int | None,
    raw_metadata: str,
    keyword: str,
    node_id: str,
) -> bytes:
    """blake2b-128 of the columns as compact JSON, a BLOB ``file_ref`` written as lowercase hex."""
    columns = (
        file_ref.hex() if isinstance(file_ref, bytes) else file_ref,
        filename,
        duration_seconds,
        bitrate_kbps,
        raw_metadata,
        keyword,
        node_id,
    )
    canonical = json.dumps(columns, ensure_ascii=False, separators=(",", ":"))
    return hashlib.blake2b(canonical.encode(), digest_size=16).digest()


def source_content_hash(columns: Sequence[bytes | str | bool | None]) -> bytes:
    """A source variant's: blake2b-128 of its columns as compact JSON, a BLOB as lowercase hex."""
    hashed = [column.hex() if isinstance(column, bytes) else column for column in columns]
    canonical = json.dumps(hashed, ensure_ascii=False, separators=(",", ":"))
    return hashlib.blake2b(canonical.encode(), digest_size=16).digest()


def file_id(network: str, native_id: str) -> FileId:  # noqa: PLR0917
    """``FileKey.file_id`` for the SQL function; an unknown network raises."""
    return FileKey(network=Network(network), native_id=native_id).file_id


def source_id(network: str, native_id: str) -> SourceId:  # noqa: PLR0917
    """``SourceKey.source_id`` for the SQL function; an unknown network or native id raises."""
    return SourceKey(network=Network(network), native_id=native_id).source_id


def content_hash_by_position(  # noqa: PLR0917
    file_ref: str | bytes,
    filename: str,
    duration_seconds: int | None,
    bitrate_kbps: int | None,
    raw_metadata: str,
    keyword: str,
    node_id: str,
) -> bytes:
    """``content_hash`` for the SQL function, which SQLite passes the columns by position."""
    return content_hash(
        file_ref=file_ref,
        filename=filename,
        duration_seconds=duration_seconds,
        bitrate_kbps=bitrate_kbps,
        raw_metadata=raw_metadata,
        keyword=keyword,
        node_id=node_id,
    )


def source_content_hash_by_position(  # noqa: PLR0917
    file_ref: bytes,
    source_ref: bytes | None,
    name: str | None,
    software: str | None,
    role: str,
    contact_point: str | None,
    connectable: int | None,
    raw_metadata: str,
    node_id: str,
) -> bytes:
    """``source_content_hash`` for the SQL function, which SQLite passes ``connectable`` as the 0
    or 1 it stores, where the store hashed a bool."""
    connectable_flag = None if connectable is None else bool(connectable)
    return source_content_hash(
        (
            file_ref,
            source_ref,
            name,
            software,
            role,
            contact_point,
            connectable_flag,
            raw_metadata,
            node_id,
        )
    )


class SqlFunction[R](Protocol):
    def __call__(self, *arguments: Any, **keywords: Any) -> R: ...


# A failed call's arguments, as its error shows them.
_SHOWN_CHARACTERS = 100


class SqlFunctionFailures:
    """The latest call a registered SQL function failed, its name, arguments and error: SQLite
    forwards only "user-defined function raised exception"."""

    def __init__(self) -> None:
        self.latest: str | None = None

    def recording[R](self, function: SqlFunction[R], *, name: str) -> SqlFunction[R]:
        """``function``, keeping a call that raises as ``latest`` before it propagates."""
        return _Recorded(function=function, name=name, failures=self)


@dataclass(frozen=True, kw_only=True)
class _Recorded[R]:
    """``function``, the SQL function ``name``, keeping a call that raises in ``failures``."""

    function: SqlFunction[R]
    name: str
    failures: SqlFunctionFailures

    def __call__(self, *arguments: Any, **keywords: Any) -> R:
        try:
            return self.function(*arguments, **keywords)
        except Exception as error:
            shown = ", ".join(map(repr, arguments))
            if len(shown) > _SHOWN_CHARACTERS:
                shown = shown[:_SHOWN_CHARACTERS] + "..."
            self.failures.latest = f"{self.name}({shown}) raised {type(error).__name__}: {error}"
            raise


def register_sql_functions(
    connection: sqlite3.Connection, *, failures: SqlFunctionFailures
) -> None:
    """Registers ``content_hash``, ``source_content_hash``, ``file_id``, ``source_id``,
    ``fold_raw_meta`` and ``iso_to_micros``, each keeping its failed call in ``failures``."""
    # Memoized up to a bound: the opening reopens the connection after migrating, which drops it.
    create_memoized_function(
        connection,
        name="content_hash",
        argument_count=7,
        function=failures.recording(content_hash_by_position, name="content_hash"),
    )
    # The SQL name keeps the spelling migration catalog/0007 calls.
    create_memoized_function(
        connection,
        name="fold_raw_meta",
        argument_count=4,
        function=failures.recording(_fold_stored, name="fold_raw_meta"),
    )
    # iso_to_micros never memoized: each observation has its own stamp, the memo would hold all.
    # The migrations' reference, the one sanctioned: remove_migration_sql_functions drops it after.
    iso_to_micros = micros.iso_to_micros  # type: ignore[deprecated]
    for name, argument_count, function in (
        ("source_content_hash", 9, source_content_hash_by_position),
        ("file_id", 2, file_id),
        ("source_id", 2, source_id),
        ("iso_to_micros", 1, iso_to_micros),
    ):
        connection.create_function(
            name, argument_count, failures.recording(function, name=name), deterministic=True
        )


# A v4 raw_meta, its [name, value] pairs folded as the mapper folds a result.
def _fold_stored(  # noqa: PLR0917
    raw_metadata: str, codec: str | None, file_type: str | None, complete: int
) -> str:
    return fold_raw_metadata(
        _unmapped_from_pairs(json.loads(raw_metadata)),
        codec=codec,
        file_type=file_type,
        complete_source_count=complete,
    ).text


def _unmapped_from_pairs(pairs: list[list[str]]) -> dict[str, object]:
    """v4's pairs as the mapper's ``unmapped``: a ``media.<k>`` under ``media``, every other name
    at its first level, a repeated name keeping its last value."""
    unmapped: dict[str, object] = {}
    media: dict[str, str] = {}
    for name, value in pairs:
        if name.startswith("media."):
            media[name.removeprefix("media.")] = value
        else:
            unmapped[name] = value
    if media:
        unmapped["media"] = media
    return unmapped


def remove_migration_sql_functions(connection: sqlite3.Connection) -> None:
    """Removes ``iso_to_micros``, which only the migrations call, so a store's SQL cannot."""
    # create_function(..., None) registers None; this call hands SQLite the NULLs that delete it.
    connection.create_window_function("iso_to_micros", 1, None)


# The operator's catalog holds 14 237 variants; one sharing none took the migration to 2.1 GB.
_MEMO_BOUND = 65_536


# A ``type`` statement, evaluated lazily: the runtime's ``_lru_cache_wrapper`` takes no parameter.
type Memo = _lru_cache_wrapper[str | bytes]


def create_memoized_function(
    connection: sqlite3.Connection,
    *,
    name: str,
    argument_count: int,
    function: SqlFunction[str | bytes],
) -> Memo:
    """Registers ``function`` as the SQL function ``name``, called once per distinct arguments
    among the latest ``_MEMO_BOUND``, and returns its memo."""
    memo = lru_cache(maxsize=_MEMO_BOUND)(function)
    connection.create_function(name, argument_count, memo, deterministic=True)
    return memo
