"""The scope of a migrated ``catalog.db`` or ``local.db``, or of a read-only connection, through
``SqliteDatabaseConnector``, for a test that only needs an open database."""

import os
import sqlite3
from abc import ABC, abstractmethod
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from weakref import finalize

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.persistence_sqlite.migration_scripts import PendingMigrations
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    ConnectionScope,
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    CopyConnector,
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


class ConnectionPreparation(ABC):
    @abstractmethod
    def prepare(self, connection: sqlite3.Connection) -> None:
        """Prepares ``connection``, configured, before its migrations."""


@dataclass(frozen=True, kw_only=True)
class _Pragma(ConnectionPreparation):
    pragma: str

    def prepare(self, connection: sqlite3.Connection) -> None:
        connection.execute(self.pragma)


@dataclass(frozen=True, kw_only=True)
class _TickFunction(ConnectionPreparation):
    ticker: FakeTicker

    def prepare(self, connection: sqlite3.Connection) -> None:
        connection.create_function("tick", 0, self.ticker.tick)


@dataclass(frozen=True, kw_only=True)
class _TickAtEachInstruction(ConnectionPreparation):
    ticker: FakeTicker

    def prepare(self, connection: sqlite3.Connection) -> None:
        connection.set_progress_handler(self.ticker.tick, 1)


@dataclass(frozen=True, kw_only=True)
class _FunctionRegistration(ConnectionPreparation):
    function_name: str

    def prepare(self, connection: sqlite3.Connection) -> None:
        connection.create_function(self.function_name, 0, int)


@dataclass(frozen=True, kw_only=True)
class _ShutdownFunction(ConnectionPreparation):
    shutdown: AsyncioShutdownRequestStore

    def prepare(self, connection: sqlite3.Connection) -> None:
        connection.create_function("request_shutdown", 0, self.shutdown.set_shutdown_requested)


class _PreparingCopier(SqlitePreMigrationCopier):
    """Prepares each connection where the connector calls its copier: once the connection is
    configured, before the migrations."""

    def __init__(self, preparation: ConnectionPreparation, *, ticker: Ticker | None = None) -> None:
        super().__init__(
            FakeTime().wall,
            ticker=ticker or FakeTicker(),
            free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
            link=os.link,
        )
        self._preparation = preparation

    def ensure_copy(
        self,
        connection: sqlite3.Connection,
        *,
        path: Path,
        pending: PendingMigrations,
        connector: CopyConnector,
    ) -> None:
        self._preparation.prepare(connection)
        super().ensure_copy(connection, path=path, pending=pending, connector=connector)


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
            FakeTime().wall, ticker=FakeTicker(), free_space_meter=free_space_meter, link=os.link
        ),
        ticker=FakeTicker(),
        free_space_meter=free_space_meter,
        memory_releaser=memory_releaser or FakeMemoryReleaser(),
        shutdown_request_reader=AsyncioShutdownRequestStore(),
    )


def database_connector_setting(
    pragma: str, *, free_space_meter: FreeSpaceMeter | None = None
) -> SqliteDatabaseConnector:
    """The same, ``pragma`` run on each connection before its migrations."""
    return database_connector_preparing(_Pragma(pragma=pragma), free_space_meter=free_space_meter)


def database_connector_preparing(
    preparation: ConnectionPreparation, *, free_space_meter: FreeSpaceMeter | None = None
) -> SqliteDatabaseConnector:
    """The same, ``preparation`` preparing each connection before its migrations."""
    return SqliteDatabaseConnector(
        _PreparingCopier(preparation),
        ticker=FakeTicker(),
        free_space_meter=free_space_meter or FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        shutdown_request_reader=AsyncioShutdownRequestStore(),
    )


def database_connector_ticked_by(ticker: FakeTicker) -> SqliteDatabaseConnector:
    """The same, ticked by ``ticker``, which a migration script ticks by ``SELECT tick();``."""
    return SqliteDatabaseConnector(
        _PreparingCopier(_TickFunction(ticker=ticker)),
        ticker=ticker,
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        shutdown_request_reader=AsyncioShutdownRequestStore(),
    )


def database_connector_ticked_by_progress(ticker: FakeTicker) -> SqliteDatabaseConnector:
    """The same, ticked by ``ticker`` at each of SQLite's virtual machine instructions, a
    ``VACUUM``'s included."""
    return SqliteDatabaseConnector(
        _PreparingCopier(_TickAtEachInstruction(ticker=ticker)),
        ticker=ticker,
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        shutdown_request_reader=AsyncioShutdownRequestStore(),
    )


def database_connector_registering(function_name: str) -> SqliteDatabaseConnector:
    """The same, the SQL function ``function_name`` registered on each connection before its
    migrations, so that a test tells the connection that migrated from one opened after."""
    return SqliteDatabaseConnector(
        _PreparingCopier(_FunctionRegistration(function_name=function_name)),
        ticker=FakeTicker(),
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        shutdown_request_reader=AsyncioShutdownRequestStore(),
    )


def database_connector_with_shutdown(
    shutdown: AsyncioShutdownRequestStore,
    *,
    requested_by_the_copier: bool = False,
    requested_by_the_connector: bool = False,
) -> SqliteDatabaseConnector:
    """The same, its shutdown read from ``shutdown``, which a migration script requests by
    ``SELECT request_shutdown();``; requested as each ticked block of the copier (the comparison,
    the copy) is entered, or of the connector (the migrations, the reclaim)."""
    return SqliteDatabaseConnector(
        _PreparingCopier(
            _ShutdownFunction(shutdown=shutdown),
            ticker=FakeShutdownRequestingTicker(shutdown.set_shutdown_requested)
            if requested_by_the_copier
            else None,
        ),
        ticker=FakeShutdownRequestingTicker(shutdown.set_shutdown_requested)
        if requested_by_the_connector
        else FakeTicker(),
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        shutdown_request_reader=shutdown,
    )


@dataclass(frozen=True, kw_only=True)
class _OpeningOnRelease(ConnectionPreparation):
    """Registers a SQL function whose release opens a reader of ``path`` into ``holders``, its
    scope entered on ``scopes``."""

    path: Path
    holders: list[sqlite3.Connection]
    scopes: ExitStack

    def prepare(self, connection: sqlite3.Connection) -> None:
        function = _ReleaseWatchedFunction()
        finalize(function, _open_holder, self.path, holders=self.holders, scopes=self.scopes)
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
        _PreparingCopier(_OpeningOnRelease(path=path, holders=holders, scopes=scopes)),
        ticker=FakeTicker(),
        free_space_meter=FakeFreeSpaceMeter(_AMPLE_BYTES),
        memory_releaser=FakeMemoryReleaser(),
        shutdown_request_reader=AsyncioShutdownRequestStore(),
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
