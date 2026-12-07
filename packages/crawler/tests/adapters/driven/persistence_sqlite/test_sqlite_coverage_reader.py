"""TDD tests for the catalog's coverage reader (spec W-D6 / §6)."""

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_coverage_reader import SqliteCoverageReader
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.identifiers import TargetId
from tests.contracts.application.ports.driven.coverage_reader_contract import (
    CoverageReaderContract,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    open_catalog,
    open_reader,
)
from tests.support.catalog_rows import insert_decision, insert_file


@pytest.fixture
def connection(catalog_db: Path) -> Iterator[sqlite3.Connection]:
    catalog = open_catalog(catalog_db)
    yield catalog
    catalog.close()


@pytest.fixture
def read_connection(catalog_db: Path) -> Iterator[sqlite3.Connection]:
    with closing(open_reader(catalog_db)) as read_connection:
        yield read_connection


class TestSqliteCoverageReader(CoverageReaderContract):
    @pytest.fixture
    def observation_writer(self, connection: sqlite3.Connection) -> SqliteObservationStore:
        return SqliteObservationStore(connection)

    @pytest.fixture
    def decision_writer(self, connection: sqlite3.Connection) -> SqliteDecisionStore:
        return SqliteDecisionStore(connection)

    @pytest.fixture
    def reader(self, read_connection: sqlite3.Connection) -> SqliteCoverageReader:
        return SqliteCoverageReader(read_connection)

    @pytest.fixture
    def unreadable_reader(self, not_a_database: Path) -> Iterator[SqliteCoverageReader]:
        with closing(open_reader(not_a_database)) as read_connection:
            yield SqliteCoverageReader(read_connection)


def _read_target_coverage(catalog_db: Path) -> Mapping[TargetId, tuple[DecisionTier, ...]]:
    with closing(open_reader(catalog_db)) as read_connection:
        return SqliteCoverageReader(read_connection).read_target_coverage()


def test_coverage_tie_break_on_id(catalog_db: Path) -> None:
    """Same hash, same decided_at, two different tiers → the larger id wins."""
    h = "b" * 32
    with closing(sqlite3.connect(catalog_db)) as connection, connection:
        insert_file(connection, native_id=h, size_bytes=200)
        insert_decision(connection, native_id=h, target_id="062A", tier="catalog")
        insert_decision(connection, native_id=h, target_id="062A", tier="download")
    coverage = _read_target_coverage(catalog_db)
    assert coverage[TargetId("062A")] == (DecisionTier.DOWNLOAD,)
