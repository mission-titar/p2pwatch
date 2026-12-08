import hashlib
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.variants import (
    SqlFunctionFailures,
    content_hash,
    create_memoized_function,
    register_sql_functions,
    remove_migration_sql_functions,
    source_content_hash,
)
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.source import SourceKey
from tests.support.adapters.driven.persistence_sqlite.named_row import rows

_HASH = "31d6cfe0d16ae931b73c59d7e0c089c0"


@pytest.fixture
def failures() -> SqlFunctionFailures:
    return SqlFunctionFailures()


@pytest.fixture
def connection(failures: SqlFunctionFailures) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:", autocommit=True)
    register_sql_functions(connection, failures=failures)
    yield connection
    connection.close()


def _hash(keyword: str = "keroro", *, node_id: str = "node-1", bitrate: int | None = 1100) -> bytes:
    return content_hash(
        file_ref=_HASH,
        filename="Kéroro 062A.avi",
        duration_seconds=None,
        bitrate_kbps=bitrate,
        raw_metadata="{}",
        keyword=keyword,
        node_id=node_id,
    )


def test_content_hash_is_blake2b_128_of_the_compact_json_of_the_columns() -> None:
    canonical = f'["{_HASH}","Kéroro 062A.avi",null,1100,"{{}}","keroro","node-1"]'
    assert _hash() == hashlib.blake2b(canonical.encode(), digest_size=16).digest()


def test_content_hash_writes_a_blob_as_lowercase_hex() -> None:
    blob = content_hash(
        file_ref=bytes.fromhex(_HASH),
        filename="Kéroro 062A.avi",
        duration_seconds=None,
        bitrate_kbps=1100,
        raw_metadata="{}",
        keyword="keroro",
        node_id="node-1",
    )
    assert blob == _hash()


def test_content_hash_tells_null_from_zero() -> None:
    assert _hash(bitrate=None) != _hash(bitrate=0)


def test_content_hash_keeps_the_boundary_between_columns() -> None:
    assert _hash(keyword="ab", node_id="c") != _hash(keyword="a", node_id="bc")


def test_content_hash_sql_function_matches_the_python_one(connection: sqlite3.Connection) -> None:
    [row] = rows(
        connection,
        sql="SELECT content_hash(?, 'Kéroro 062A.avi', NULL, 1100, '{}', 'keroro', 'node-1')"
        " AS content_hash",
        parameters=(_HASH,),
    )
    assert row["content_hash"] == _hash()


@pytest.mark.parametrize(
    ("pairs", "unmapped"),
    [
        ([], "{}"),
        (
            [["0x0308", "0"], ["media.title", "Kéroro"], ["0x0308", "1"]],
            '{"0x0308": "1", "media": {"title": "Kéroro"}}',
        ),
    ],
    ids=["empty", "media-and-repeated"],
)
def test_fold_raw_meta_sql_function_folds_old_pairs_as_the_mapper_folds_a_result(
    *, connection: sqlite3.Connection, pairs: list[list[str]], unmapped: str
) -> None:
    [row] = rows(
        connection,
        sql="SELECT fold_raw_meta(?, 'xvid', NULL, 2) AS raw_meta",
        parameters=(json.dumps(pairs, ensure_ascii=False),),
    )
    assert row["raw_meta"] == (
        '{"codec": "xvid", "complete_source_count": 2, "file_type": null,'
        f' "unmapped": {unmapped}}}'
    )


@dataclass(frozen=True, kw_only=True)
class _RecordedRepeat:
    """``text`` repeated ``number`` times, each call kept in ``calls``."""

    calls: list[tuple[str, int]]

    def __call__(self, text: str, number: int) -> str:  # noqa: PLR0917
        self.calls.append((text, number))
        return text * number


def test_a_memoized_sql_function_calls_its_function_once_per_distinct_arguments() -> None:
    calls: list[tuple[str, int]] = []
    repeat = _RecordedRepeat(calls=calls)
    connection = sqlite3.connect(":memory:", autocommit=True)
    create_memoized_function(connection, name="repeat", argument_count=2, function=repeat)
    repeated = rows(
        connection,
        sql="SELECT repeat(c, 2) AS repeated"
        " FROM (SELECT 'a' AS c UNION ALL SELECT 'a' UNION ALL SELECT 'b')",
    )
    connection.close()
    assert repeated == [{"repeated": "aa"}, {"repeated": "aa"}, {"repeated": "bb"}]
    assert calls == [("a", 2), ("b", 2)]


def _echo(value: int) -> str:
    return str(value)


def test_a_memoized_sql_function_keeps_at_most_65_536_entries() -> None:
    connection = sqlite3.connect(":memory:", autocommit=True)
    memo = create_memoized_function(connection, name="echo", argument_count=1, function=_echo)
    connection.execute(
        "WITH RECURSIVE n(value) AS (SELECT 1 UNION ALL SELECT value + 1 FROM n"
        " WHERE value < 65537) SELECT count(echo(value)) FROM n"
    ).fetchall()
    connection.close()
    assert memo.cache_info().currsize == 65_536


def test_each_registration_memoizes_apart() -> None:
    first = sqlite3.connect(":memory:", autocommit=True)
    second = sqlite3.connect(":memory:", autocommit=True)
    first_memo = create_memoized_function(first, name="echo", argument_count=1, function=_echo)
    second_memo = create_memoized_function(second, name="echo", argument_count=1, function=_echo)
    first.execute("SELECT echo(1)").fetchall()
    first.close()
    second.close()
    assert (first_memo.cache_info().currsize, second_memo.cache_info().currsize) == (1, 0)


def test_iso_to_micros_sql_function_matches_the_python_one(connection: sqlite3.Connection) -> None:
    [row] = rows(
        connection, sql="SELECT iso_to_micros('1970-01-01T00:00:00.000001+00:00') AS micros"
    )
    assert row["micros"] == 1


def test_removing_the_migration_functions_removes_iso_to_micros_alone(
    connection: sqlite3.Connection,
) -> None:
    remove_migration_sql_functions(connection)
    with pytest.raises(sqlite3.OperationalError, match="no such function: iso_to_micros"):
        connection.execute("SELECT iso_to_micros('1970-01-01T00:00:00.000001+00:00')")
    names = rows(
        connection,
        sql="SELECT name FROM pragma_function_list"
        " WHERE name IN ('content_hash', 'file_id', 'fold_raw_meta', 'iso_to_micros')"
        " ORDER BY name",
    )
    assert names == [{"name": "content_hash"}, {"name": "file_id"}, {"name": "fold_raw_meta"}]


def test_file_id_sql_function_is_the_file_key_file_id(connection: sqlite3.Connection) -> None:
    [row] = rows(connection, sql="SELECT file_id('ed2k', ?) AS file_id", parameters=(_HASH,))
    assert row["file_id"] == FileKey(network=Network.ED2K, native_id=_HASH).file_id


def test_file_id_sql_function_refuses_an_unknown_network(connection: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.OperationalError, match="user-defined function raised"):
        connection.execute("SELECT file_id('kad', ?)", (_HASH,)).fetchone()


@pytest.mark.parametrize(
    ("sql", "failure"),
    [
        (
            "SELECT file_id('kad', 'ab')",
            "file_id('kad', 'ab') raised ValueError: 'kad' is not a valid Network",
        ),
        (
            "SELECT fold_raw_meta('[', NULL, NULL, 0)",
            "fold_raw_meta('[', None, None, 0) raised JSONDecodeError:"
            " Expecting value: line 1 column 2 (char 1)",
        ),
    ],
    ids=["plain", "memoized"],
)
def test_a_failing_sql_function_keeps_its_call_and_its_error(
    *, connection: sqlite3.Connection, failures: SqlFunctionFailures, sql: str, failure: str
) -> None:
    with pytest.raises(sqlite3.OperationalError, match="user-defined function raised"):
        connection.execute(sql).fetchone()
    assert failures.latest == failure


def test_a_failing_call_s_arguments_are_cut_to_100_characters(
    *, connection: sqlite3.Connection, failures: SqlFunctionFailures
) -> None:
    with pytest.raises(sqlite3.OperationalError):
        connection.execute("SELECT file_id('kad', ?)", ("x" * 200,)).fetchone()
    shown = f"'kad', '{'x' * 200}'"[:100]
    assert failures.latest == f"file_id({shown}...) raised ValueError: 'kad' is not a valid Network"


def test_no_failing_call_keeps_nothing(
    *, connection: sqlite3.Connection, failures: SqlFunctionFailures
) -> None:
    connection.execute("SELECT file_id('ed2k', ?)", (_HASH,)).fetchone()
    assert failures.latest is None


def test_source_id_sql_function_is_the_source_key_source_id(connection: sqlite3.Connection) -> None:
    [row] = rows(connection, sql="SELECT source_id('ed2k', ?) AS source_id", parameters=(_HASH,))
    assert row["source_id"] == SourceKey(network=Network.ED2K, native_id=_HASH).source_id


@pytest.mark.parametrize(("stored", "hashed"), [(1, True), (0, False), (None, None)])
def test_source_content_hash_sql_function_hashes_connectable_as_the_bool_the_store_hashed(
    *, connection: sqlite3.Connection, stored: int | None, hashed: bool | None
) -> None:
    columns = (bytes.fromhex(_HASH), None, "AnimuseeFMR", None, "queued", None)
    [row] = rows(
        connection,
        sql="SELECT source_content_hash(?, ?, ?, ?, ?, ?, ?, '{}', 'node-1') AS content_hash",
        parameters=(*columns, stored),
    )
    assert row["content_hash"] == source_content_hash((*columns, hashed, "{}", "node-1"))
