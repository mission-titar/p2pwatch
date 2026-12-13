"""An exclusive opening: the database held from its first access until the connection closes."""

import sqlite3
from collections.abc import Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager
from pathlib import Path
from typing import Literal, assert_never, get_args

import pytest

from p2pwatch.domain.held_database_error import HeldDatabaseError
from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.adapters.driven.persistence_sqlite.older_catalog import catalog_scope_at
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    database_connector,
    database_connector_held_at_reopen,
    reader_scope,
)

_CATALOG_VERSION = database_connector().catalog_version()


type _Holder = Literal["idle writer", "idle reader"]


@contextmanager
def _idle_reader(path: Path) -> Iterator[sqlite3.Connection]:
    with reader_scope(path) as reader:
        reader.execute("SELECT count(*) FROM sqlite_schema").fetchone()
        yield reader


def _holder(holder: _Holder, *, path: Path) -> AbstractContextManager[sqlite3.Connection]:
    """The idle connection to ``path`` that ``holder`` names, the writer's at version 5."""
    match holder:
        case "idle writer":
            return catalog_scope_at(path, version=5)
        case "idle reader":
            return _idle_reader(path)
        case _:  # pragma: no cover
            assert_never(holder)


def _version(path: Path) -> int:
    with reader_scope(path) as connection:
        (row,) = rows(connection, sql="PRAGMA user_version")
        version: int = row["user_version"]
        return version


@pytest.mark.parametrize("holder", get_args(_Holder.__value__))
def test_an_exclusive_opening_beside_another_connection_raises_held_database_error(
    *, tmp_path: Path, holder: _Holder
) -> None:
    path = tmp_path / "catalog.db"
    with catalog_scope_at(path, version=5):
        pass
    with (
        _holder(holder, path=path),
        pytest.raises(HeldDatabaseError) as refusal,
        database_connector().catalog(path, exclusive=True),
    ):
        pass

    assert str(refusal.value) == f"{path} is held by another process"
    assert _version(path) == 5
    assert list(tmp_path.glob("*.pre-*")) == []


@pytest.mark.parametrize(
    "version", [_CATALOG_VERSION, 5], ids=["nothing pending", "reopened after a block"]
)
def test_an_exclusive_opening_holds_the_database_until_it_closes(
    *, tmp_path: Path, version: int
) -> None:
    path = tmp_path / "catalog.db"
    with catalog_scope_at(path, version=version):
        pass

    with (
        database_connector().catalog(path, exclusive=True),
        pytest.raises(sqlite3.OperationalError, match="database is locked"),
        _idle_reader(path),
    ):
        pass

    assert _version(path) == _CATALOG_VERSION


def test_a_database_held_alone_opens_in_wal_once_closed(tmp_path: Path) -> None:
    path = tmp_path / "catalog.db"
    with database_connector().catalog(path, exclusive=True):
        pass

    with catalog_scope(path) as connection:
        assert rows(connection, sql="PRAGMA journal_mode") == [{"journal_mode": "wal"}]


def test_a_reopen_that_finds_the_database_held_raises_it_migrated_its_copy_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / "catalog.db"
    with catalog_scope_at(path, version=5):
        pass
    holders: list[sqlite3.Connection] = []
    with ExitStack() as scopes:
        connector = database_connector_held_at_reopen(path, holders=holders, scopes=scopes)
        with (
            pytest.raises(HeldDatabaseError, match="is held by another process"),
            connector.catalog(path, exclusive=True),
        ):
            pass

    assert len(holders) == 1
    assert _version(path) == _CATALOG_VERSION
    with reader_scope(path) as connection:
        assert rows(connection, sql="PRAGMA quick_check") == [{"quick_check": "ok"}]
    assert [file.name.rpartition(".")[0] for file in tmp_path.glob("*.pre-*")] == [
        "catalog.db.pre-0006"
    ]
