"""A connection scope: opened at its entry, closed at its exit however its block ends."""

import asyncio
import sqlite3

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import ConnectionScope


class _CountedOpening:
    """Opens a connection in memory at each call, keeping each one it opened."""

    def __init__(self) -> None:
        self.opened: list[sqlite3.Connection] = []

    def __call__(self) -> sqlite3.Connection:
        connection = sqlite3.connect(":memory:")
        self.opened.append(connection)
        return connection


def _is_closed(connection: sqlite3.Connection) -> bool:
    try:
        connection.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def test_a_scope_opens_its_connection_at_its_entry() -> None:
    opening = _CountedOpening()
    scope = ConnectionScope(opening)
    opened_before = len(opening.opened)

    with scope as connection:
        assert (opened_before, opening.opened) == (0, [connection])


def test_a_with_closes_its_connection_at_its_end() -> None:
    with ConnectionScope(_CountedOpening()) as connection:
        pass

    assert _is_closed(connection)


def test_a_with_closes_its_connection_when_its_block_raises() -> None:
    opening = _CountedOpening()

    with pytest.raises(ValueError, match="the block's"), ConnectionScope(opening):
        raise ValueError("the block's")

    assert [_is_closed(connection) for connection in opening.opened] == [True]


@pytest.mark.asyncio
async def test_an_async_with_opens_its_connection_at_its_entry_and_closes_it_at_its_end() -> None:
    opening = _CountedOpening()
    scope = ConnectionScope(opening)
    opened_before = len(opening.opened)

    async with scope as connection:
        opened_inside = list(opening.opened)

    assert (opened_before, opened_inside, _is_closed(connection)) == (0, [connection], True)


@pytest.mark.asyncio
async def test_a_cancel_inside_an_async_with_as_the_shutdown_deadline_s_closes_its_connection() -> (
    None
):
    opening = _CountedOpening()

    with pytest.raises(asyncio.CancelledError):
        async with ConnectionScope(opening):
            raise asyncio.CancelledError

    assert [_is_closed(connection) for connection in opening.opened] == [True]
