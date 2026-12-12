"""The scope of a migrated ``catalog.db`` or ``local.db``, or of a read-only connection, through
``SqliteDatabaseConnector``, for a test that only needs an open database."""

import sqlite3
from contextlib import ExitStack
from pathlib import Path
from typing import Protocol
from weakref import finalize

from p2pwatch.adapters.driven.persistence_sqlite.migration_scripts import PendingMigrations
from p2pwatch.adapters.driven.persistence_sqlite.reader_connector import ReaderConnector
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    ConnectionScope,
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    SqlitePreMigrationCopier,
)
from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter
from p2pwatch.application.ports.driven.memory_releaser import MemoryReleaser
from p2pwatch.application.ports.driven.ticker import Ticker
from tests.fakes.adapters.driven.fake_free_space_meter import FakeFreeSpaceMeter
from tests.fakes.adapters.driven.fake_memory_releaser import FakeMemoryReleaser
from tests.fakes.adapters.driven.fake_shutdown_requesting_ticker import (
    FakeShutdownRequestingTicker,
)
from tests.fakes.adapters.driven.fake_ticker import FakeTicker
from tests.fakes.adapters.driven.fake_time import FakeTime

_AMPLE_BYTES = 1 << 62


def _never_requested() -> bool:
    return False


class ShutdownFlag:
    """A shutdown a test requests, from Python or by ``SELECT request_shutdown();`` in a
    migration script."""

    def __init__(self) -> None:
        self._requested = False

    def request(self) -> None:
        self._requested = True

    def is_requested(self) -> bool:
        return self._requested


class _Preparation(Protocol):
    def __call__(self, connection: sqlite3.Connection, /) -> object: ...


class _PreparingCopier(SqlitePreMigrationCopier):
    """Prepares each connection where the connector calls its copier: once the connection is
    configured, before the migrations."""

    def __init__(self, prepare: _Preparation, *, ticker: Ticker | None = None) -> None:
        super().__init__(
            FakeTime().wall,
            ticker=ticker or FakeTicker(),
            free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        )
        self._prepare = prepare

    def ensure_copy(
        self,
        connection: sqlite3.Connection,
        *,
        path: Path,
        pending: PendingMigrations,
        reader_connector: ReaderConnector,
    ) -> None:
        self._prepare(connection)
        super().ensure_copy(
            connection, path=path, pending=pending, reader_connector=reader_connector
        )


def database_connector(
    *,
    free_space_meter: FreeSpaceMeter | None = None,
    memory_releaser: MemoryReleaser | None = None,
) -> SqliteDatabaseConnector:
    """A connector whose pre-migration copies are named from a ``FakeTime``, ticked by a
    ``FakeTicker`` and never short of space, unless ``free_space_meter`` measures otherwise,
    releasing memory through a ``FakeMemoryReleaser`` unless ``memory_releaser`` is given."""
    free_space_meter = free_space_meter or FakeFreeSpaceMeter(_AMPLE_BYTES)
    return SqliteDatabaseConnector(
        SqlitePreMigrationCopier(
            FakeTime().wall, ticker=FakeTicker(), free_space_meter=free_space_meter
        ),
        ticker=FakeTicker(),
        free_space_meter=free_space_meter,
        memory_releaser=memory_releaser or FakeMemoryReleaser(),
        is_shutdown_requested=_never_requested,
    )


def database_connector_setting(
    pragma: str, *, free_space_meter: FreeSpaceMeter | None = None
) -> SqliteDatabaseConnector:
    """The same, ``pragma`` run on each connection before its migrations."""
    return database_connector_preparing(
        lambda connection: connection.execute(pragma), free_space_meter=free_space_meter
    )


def database_connector_preparing(
    prepare: _Preparation, *, free_space_meter: FreeSpaceMeter | None = None
) -> SqliteDatabaseConnector:
    """The same, ``prepare`` called on each connection before its migrations."""
    return SqliteDatabaseConnector(
        _PreparingCopier(prepare),
        ticker=FakeTicker(),
        free_space_meter=free_space_meter or FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        is_shutdown_requested=_never_requested,
    )


def database_connector_ticked_by(ticker: FakeTicker) -> SqliteDatabaseConnector:
    """The same, ticked by ``ticker``, which a migration script ticks by ``SELECT tick();``."""
    return SqliteDatabaseConnector(
        _PreparingCopier(lambda connection: connection.create_function("tick", 0, ticker.tick)),
        ticker=ticker,
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        is_shutdown_requested=_never_requested,
    )


def database_connector_ticked_by_progress(ticker: FakeTicker) -> SqliteDatabaseConnector:
    """The same, ticked by ``ticker`` at each of SQLite's virtual machine instructions, a
    ``VACUUM``'s included."""
    return SqliteDatabaseConnector(
        _PreparingCopier(lambda connection: connection.set_progress_handler(ticker.tick, 1)),
        ticker=ticker,
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        is_shutdown_requested=_never_requested,
    )


def database_connector_registering(function_name: str) -> SqliteDatabaseConnector:
    """The same, the SQL function ``function_name`` registered on each connection before its
    migrations, so that a test tells the connection that migrated from one opened after."""
    return SqliteDatabaseConnector(
        _PreparingCopier(lambda connection: connection.create_function(function_name, 0, int)),
        ticker=FakeTicker(),
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        is_shutdown_requested=_never_requested,
    )


def database_connector_with_shutdown(
    shutdown: ShutdownFlag,
    *,
    requested_by_the_copier: bool = False,
    requested_by_the_connector: bool = False,
) -> SqliteDatabaseConnector:
    """The same, its shutdown read from ``shutdown``, which a migration script requests by
    ``SELECT request_shutdown();``; requested as each ticked block of the copier (the comparison,
    the copy) is entered, or of the connector (the migrations, the reclaim)."""
    return SqliteDatabaseConnector(
        _PreparingCopier(
            lambda connection: connection.create_function("request_shutdown", 0, shutdown.request),
            ticker=FakeShutdownRequestingTicker(shutdown.request)
            if requested_by_the_copier
            else None,
        ),
        ticker=FakeShutdownRequestingTicker(shutdown.request)
        if requested_by_the_connector
        else FakeTicker(),
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        is_shutdown_requested=shutdown.is_requested,
    )


def _register_opening_on_release(
    connection: sqlite3.Connection,
    *,
    path: Path,
    holders: list[sqlite3.Connection],
    scopes: ExitStack,
) -> None:
    """Registers a SQL function on ``connection`` whose release opens a reader of ``path`` into
    ``holders``, its scope entered on ``scopes``."""
    function = _ReleaseWatchedFunction()
    finalize(function, _open_holder, path, holders=holders, scopes=scopes)
    connection.create_function("open_on_release", 0, function)


class _ReleaseWatchedFunction:
    """A SQL function no statement calls, built anew at each registration: ``finalize`` watches
    its identity to see SQLite release it."""

    def __call__(self) -> None: ...


def _open_holder(path: Path, *, holders: list[sqlite3.Connection], scopes: ExitStack) -> None:
    holder = scopes.enter_context(reader_scope(path))
    holder.execute("SELECT count(*) FROM sqlite_schema").fetchone()
    holders.append(holder)


def database_connector_held_at_reopen(
    path: Path, *, holders: list[sqlite3.Connection], scopes: ExitStack
) -> SqliteDatabaseConnector:
    """The same, another connection reading ``path`` in the instant between the first connection's
    close and the reopen: SQLite releases a closed connection's functions once its file is."""
    return SqliteDatabaseConnector(
        _PreparingCopier(
            lambda connection: _register_opening_on_release(
                connection, path=path, holders=holders, scopes=scopes
            )
        ),
        ticker=FakeTicker(),
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        is_shutdown_requested=_never_requested,
    )


def catalog_scope(path: Path) -> ConnectionScope:
    """Opens/migrates ``catalog.db``."""
    return database_connector().catalog(path)


def local_scope(path: Path) -> ConnectionScope:
    """Opens/migrates ``local.db``."""
    return database_connector().local(path)


def reader_scope(path: Path) -> ConnectionScope:
    """Opens ``path`` read-only."""
    return database_connector().reader(path)
