"""Read-only SQL console execution adapter (monolith-consolidation spec §11).

This is an ADAPTER (an I/O boundary), so unlike the pure domain it MAY use ``sqlite3`` directly;
it measures time on the ``MonotonicClock`` it is given. It runs an operator-supplied SQL string
against a FRESH read-only connection and returns a ``QueryAnswer`` (rows + timing) or a
``QueryFailure``.

Why a fresh, dedicated connection per query (not the serving thread's own): the console sets a
PER-QUERY progress handler (the monotonic budget's abort) and a runaway query is aborted mid-flight;
isolating that on its own connection keeps it from disturbing the connections the pages read on.
The connection is closed at its scope's exit.

Its guardrails make this structurally safe against a hostile / clumsy operator (writes are
already impossible, so these are the real risks, spec §11/§12):

- **Read-only** is doubly enforced by the connector's ``reader`` it opens its connection through
  (OS-level ``mode=ro`` PLUS ``PRAGMA query_only=ON``): a write raises ``sqlite3.OperationalError``
  ("attempt to write a readonly database"), mapped to a clear read-only error.
- **One database**: ``SQLITE_LIMIT_ATTACHED`` set to 0 refuses ``ATTACH`` and ``VACUUM INTO``,
  which create their file whatever ``mode=ro`` and ``query_only`` say.
- **Single statement**: ``Cursor.execute`` runs exactly one statement and rejects a second
  ("SELECT 1; SELECT 2") with ``sqlite3.ProgrammingError`` ("You can only execute one statement at
  a time"), mapped to a single-statement error.
- **Monotonic timeout**: a ``set_progress_handler`` callback fires every
  ``budget_check_instructions`` VM steps and returns non-zero once the time elapsed on the
  monotonic clock exceeds the budget, which aborts the query with ``sqlite3.OperationalError``
  ("interrupted"). A mutable flag records the abort so the handler can be distinguished from an
  unrelated ``OperationalError`` (e.g. a syntax error).
- **Row cap**: at most ``row_cap`` rows are returned; one extra row is fetched to detect (and flag)
  truncation.

**Boundary discipline.** Elsewhere in the codebase, a bug in in-process 100%-tested code propagates,
and fails its iteration. This adapter is the deliberate exception: a console query is *arbitrary
operator input*, so a malformed query, a write attempt, a multi-statement input, a runaway query,
or any other ``sqlite3.Error`` is EXPECTED user error and is absorbed into a ``QueryFailure``
instead of crashing the request handler. This is a documented boundary absorption, NOT a silent
swallow of an internal bug (which would still surface: a bug in this module's own logic is not a
``sqlite3.Error`` and would propagate).
"""

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from p2pwatch.adapters.driven.persistence_sqlite.errors import PersistenceError
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    SqliteDatabaseConnector,
)
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.sql_executor import SqlExecutor
from p2pwatch.domain.console_query import QueryAnswer, QueryFailure
from p2pwatch.domain.monotonic_instant import MonotonicInstant


def _stringify(cell: object) -> str:
    """Render a cell for display: ``None`` becomes the literal ``NULL`` (an empty cell would be
    ambiguous), a BLOB its lowercase hex, everything else its ``str``."""
    if cell is None:
        return "NULL"
    return cell.hex() if isinstance(cell, bytes) else str(cell)


class SqliteSqlExecutor(SqlExecutor):
    """Runs the console's SQL on the SQLite database at ``db_path``, in a ``reader`` scope of
    ``connector``, its budget measured on ``monotonic_clock`` every
    ``budget_check_instructions`` VM steps."""

    def __init__(
        self,
        db_path: Path,
        *,
        connector: SqliteDatabaseConnector,
        monotonic_clock: MonotonicClock,
        budget_check_instructions: int,
    ) -> None:
        self._db_path = db_path
        self._connector = connector
        self._monotonic_clock = monotonic_clock
        self._budget_check_instructions = budget_check_instructions

    def execute(
        self, sql: str, *, row_cap: int, time_limit: timedelta
    ) -> QueryAnswer | QueryFailure:
        try:
            with self._connector.reader(self._db_path) as connection:
                return _run_query(
                    connection=connection,
                    sql=sql,
                    row_cap=row_cap,
                    budget=time_limit,
                    monotonic_clock=self._monotonic_clock,
                    budget_check_instructions=self._budget_check_instructions,
                )
        except PersistenceError as error:
            return QueryFailure(message=f"SQL error: {error}")


@dataclass(kw_only=True)
class _QueryBudget:
    """The query's progress handler, aborting it once ``budget`` has passed since ``start``."""

    monotonic_clock: MonotonicClock
    start: MonotonicInstant
    budget: timedelta
    aborted: bool = False

    def __call__(self) -> int:
        # Abort (non-zero) once the monotonic budget is exceeded; record it so the
        # OperationalError handler can tell a timeout abort from a genuine SQL error.
        if self.monotonic_clock.now() - self.start > self.budget:
            self.aborted = True
            return 1
        return 0


def _run_query(
    *,
    connection: sqlite3.Connection,
    sql: str,
    row_cap: int,
    budget: timedelta,
    monotonic_clock: MonotonicClock,
    budget_check_instructions: int,
) -> QueryAnswer | QueryFailure:
    """Run ``sql`` on the read-only ``connection``.

    See the module docstring for the guardrails and the deliberate absorption of
    ``sqlite3.Error`` into a ``QueryFailure``.
    """
    connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    start = monotonic_clock.now()
    query_budget = _QueryBudget(monotonic_clock=monotonic_clock, start=start, budget=budget)
    connection.set_progress_handler(query_budget, budget_check_instructions)
    try:
        # Positional rows: a query may repeat a column name, and the console keeps the order.
        cursor = connection.cursor()
        cursor.row_factory = None
        cursor.execute(sql)
        fetched = cursor.fetchmany(row_cap + 1)
        elapsed = monotonic_clock.now() - start
        truncated = len(fetched) > row_cap
        kept = fetched[:row_cap]
        description = cursor.description
        columns = tuple(col[0] for col in description) if description is not None else ()
        rows = tuple(tuple(_stringify(cell) for cell in row) for row in kept)
        return QueryAnswer(columns=columns, rows=rows, elapsed=elapsed, truncated=truncated)
    except sqlite3.OperationalError as exc:
        if query_budget.aborted:
            seconds = budget.total_seconds()
            return QueryFailure(
                message=f"Query aborted: it exceeded the {seconds:g} second time limit."
            )
        if "too many attached databases" in str(exc):
            return QueryFailure(
                message="ATTACH and VACUUM INTO are not allowed: they open another database file."
            )
        if "readonly" in str(exc):
            return QueryFailure(
                message="The database is read-only. Only read queries (SELECT) are allowed."
            )
        return QueryFailure(message=f"SQL error: {exc}")
    except sqlite3.ProgrammingError:
        # In this console (no parameter binding) the sole realistic ProgrammingError is the
        # multi-statement guard ("You can only execute one statement at a time").
        return QueryFailure(message="Only a single SQL statement is allowed per query.")
    except sqlite3.Error as exc:
        # Catch-all for any other sqlite3 failure (e.g. a DataError: blob too big). Absorbed
        # into a failure, per the boundary discipline in the module docstring.
        return QueryFailure(message=f"SQL error: {exc}")
