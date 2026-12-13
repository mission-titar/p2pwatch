"""The SQLite source reader's contract, and what no Writer seeds: a tie, a file never observed."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, assert_never, get_args

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.errors import PersistenceError
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_observation_store import (
    SqliteSourceObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_reader import SqliteSourceReader
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.sharing_period import PeriodWindow
from tests.contracts.application.ports.driven.source_reader_contract import SourceReaderContract
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    reader_scope,
)
from tests.support.catalog_rows import (
    insert_file,
    insert_observation,
    insert_source,
    insert_source_observation,
    insert_source_variant,
    source_id,
)

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_LIMIT = 50


@pytest.fixture
def connection(catalog_db: Path) -> Iterator[sqlite3.Connection]:
    with catalog_scope(catalog_db) as catalog:
        yield catalog


@pytest.fixture
def read_connection(catalog_db: Path) -> Iterator[sqlite3.Connection]:
    with reader_scope(catalog_db) as read_connection:
        yield read_connection


class TestSqliteSourceReader(SourceReaderContract):
    @pytest.fixture
    def observation_writer(self, connection: sqlite3.Connection) -> SqliteObservationStore:
        return SqliteObservationStore(connection)

    @pytest.fixture
    def source_observation_writer(
        self, connection: sqlite3.Connection
    ) -> SqliteSourceObservationStore:
        return SqliteSourceObservationStore(connection)

    @pytest.fixture
    def reader(self, read_connection: sqlite3.Connection) -> SqliteSourceReader:
        return SqliteSourceReader(read_connection)

    @pytest.fixture
    def unreadable_reader(self, not_a_database: Path) -> Iterator[SqliteSourceReader]:
        with reader_scope(not_a_database) as read_connection:
            yield SqliteSourceReader(read_connection)


# ---------------------------------------------------------------------------
# Tests: a file's source history as periods (2026-10-13-append-only-source-points.md, D6)
# ---------------------------------------------------------------------------

_USER = "1f2e" * 8
_NAME = "AnimuseeFMR"
_S = 1_000_000  # a second in microseconds


def _at(micros: int) -> datetime:
    return _EPOCH + timedelta(microseconds=micros)


_WINDOW = PeriodWindow(since=_EPOCH, until=_at(100_000 * _S), gap=timedelta(seconds=90))


def test_the_periods_started_by_one_reading_come_the_latest_recorded_variant_first(
    catalog_db: Path,
) -> None:
    # A tie the port leaves unstated: no page cuts through it.
    roles = ("queued", "sending", "standby")
    with closing(sqlite3.connect(catalog_db)) as connection, connection:
        insert_file(connection, native_id="a" * 32)
        insert_source(connection, user_hash=_USER)
        for role in roles:
            variant = insert_source_variant(
                connection, native_id="a" * 32, user_hash=_USER, role=role
            )
            insert_source_observation(connection, variant_id=variant, observed_at_micros=0)
    with reader_scope(catalog_db) as read_connection:
        periods = SqliteSourceReader(read_connection).read_sharing_periods(
            FileKey(network=Network.ED2K, native_id="a" * 32), window=_WINDOW
        )
    assert [period.role for period in periods] == list(reversed(roles))


# ---------------------------------------------------------------------------
# Tests: the page of a source and the page of a name (stage 4 spec, D13)
# ---------------------------------------------------------------------------


def test_a_page_leaves_out_the_periods_on_a_file_never_observed(catalog_db: Path) -> None:
    # No Writer records an observation on a file never observed: only a forged merge source brings
    # one.
    never_observed, observed = "a" * 32, "b" * 32
    with closing(sqlite3.connect(catalog_db)) as connection, connection:
        insert_file(connection, native_id=never_observed)
        insert_file(connection, native_id=observed)
        insert_observation(connection, native_id=observed, filename="keroro_s2e62a_vf.avi")
        insert_source(connection, user_hash=_USER)
        for native_id in (never_observed, observed):
            for user_hash in (_USER, None):
                variant = insert_source_variant(
                    connection, native_id=native_id, user_hash=user_hash, name=_NAME
                )
                insert_source_observation(connection, variant_id=variant, observed_at_micros=0)
    with reader_scope(catalog_db) as read_connection:
        reader = SqliteSourceReader(read_connection)
        source_history = reader.read_source_history(
            source_id(_USER), limit=_LIMIT, offset=0, window=_WINDOW
        )
        name_history = reader.read_source_name_history(
            _NAME, limit=_LIMIT, offset=0, window=_WINDOW
        )
    file = FileKey(network=Network.ED2K, native_id=observed)
    for history in (source_history, name_history):
        assert history is not None
        assert [period.file for period in history.sharing_periods] == [file]
        assert history.best_filename_by_file == {file: "keroro_s2e62a_vf.avi"}


type _Read = Literal["known sources", "source history", "name history", "sharing periods"]


def _read_of_an_unknown_network(read: _Read, *, reader: SqliteSourceReader) -> object:
    """``reader``'s read ``read`` names, of a source whose network no code knows."""
    match read:
        case "known sources":
            return reader.read_known_sources(search_text=None, limit=_LIMIT, offset=0)
        case "source history":
            # A window after its observation: the source alone is read.
            return reader.read_source_history(
                source_id(_USER),
                limit=_LIMIT,
                offset=0,
                window=PeriodWindow(since=_at(_S), until=_at(2 * _S), gap=_WINDOW.gap),
            )
        case "name history":
            return reader.read_source_name_history(_NAME, limit=_LIMIT, offset=0, window=_WINDOW)
        case "sharing periods":
            return reader.read_sharing_periods(
                FileKey(network=Network.ED2K, native_id="a" * 32), window=_WINDOW
            )
        case _:  # pragma: no cover
            assert_never(read)


@pytest.mark.parametrize("read", get_args(_Read.__value__))
def test_a_stored_source_that_cannot_be_read_back_raises_persistence_error(
    *, catalog_db: Path, read: _Read
) -> None:
    with closing(sqlite3.connect(catalog_db)) as connection, connection:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        insert_file(connection, native_id="a" * 32)
        insert_observation(connection, native_id="a" * 32, filename="keroro_s2e62a_vf.avi")
        connection.execute(
            "INSERT INTO sources (source_id, network, native_id) VALUES (?, 'bogus', ?)",
            (source_id(_USER), _USER),
        )
        variant = insert_source_variant(connection, native_id="a" * 32, user_hash=_USER, name=_NAME)
        insert_source_observation(connection, variant_id=variant, observed_at_micros=0)
    with (
        reader_scope(catalog_db) as read_connection,
        pytest.raises(PersistenceError, match="^a stored value cannot be read: 'bogus'"),
    ):
        _read_of_an_unknown_network(read, reader=SqliteSourceReader(read_connection))
