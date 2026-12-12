"""A connection scope: opened at its entry, closed at its exit however its block ends."""

import asyncio
import gc
import sqlite3
import warnings
from contextlib import suppress
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    ConnectionScope,
    Opening,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    database_connector,
)

_CALL = "reader(/data/catalog.db)"


class _CountedOpening:
    """Opens a connection in memory at each call, keeping each one it opened."""

    def __init__(self) -> None:
        self.opened: list[sqlite3.Connection] = []

    def __call__(self) -> sqlite3.Connection:
        connection = sqlite3.connect(":memory:")
        self.opened.append(connection)
        return connection


def _refused_opening() -> sqlite3.Connection:
    raise sqlite3.OperationalError("unable to open database file")


def _resource_warnings(caught: list[warnings.WarningMessage]) -> list[str]:
    return [str(warning.message) for warning in caught if warning.category is ResourceWarning]


def _is_closed(connection: sqlite3.Connection) -> bool:
    try:
        connection.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def test_a_scope_opens_its_connection_at_its_entry() -> None:
    opening = _CountedOpening()
    scope = ConnectionScope(opening, opening_call=_CALL)
    opened_before = len(opening.opened)

    with scope as connection:
        assert (opened_before, opening.opened) == (0, [connection])


def test_a_with_closes_its_connection_at_its_end() -> None:
    with ConnectionScope(_CountedOpening(), opening_call=_CALL) as connection:
        pass

    assert _is_closed(connection)


def test_a_with_closes_its_connection_when_its_block_raises() -> None:
    opening = _CountedOpening()

    with (
        pytest.raises(ValueError, match="the block's"),
        ConnectionScope(opening, opening_call=_CALL),
    ):
        raise ValueError("the block's")

    assert [_is_closed(connection) for connection in opening.opened] == [True]


@pytest.mark.asyncio
async def test_an_async_with_opens_its_connection_at_its_entry_and_closes_it_at_its_end() -> None:
    opening = _CountedOpening()
    scope = ConnectionScope(opening, opening_call=_CALL)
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
        async with ConnectionScope(opening, opening_call=_CALL):
            raise asyncio.CancelledError

    assert [_is_closed(connection) for connection in opening.opened] == [True]


def test_a_scope_never_entered_warns_at_its_destruction_naming_its_opening() -> None:
    opening = _CountedOpening()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        scope = ConnectionScope(opening, opening_call=_CALL)
        del scope

    assert (_resource_warnings(caught), opening.opened) == (
        ["the scope of reader(/data/catalog.db) was never entered, so it opened nothing"],
        [],
    )


@pytest.mark.parametrize(
    ("opening", "block_raises"),
    [(_CountedOpening(), False), (_CountedOpening(), True), (_refused_opening, False)],
    ids=["its block ends", "its block raises", "its opening raises"],
)
def test_a_scope_entered_warns_nothing_at_its_destruction(
    *, opening: Opening, block_raises: bool
) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with (
            suppress(ValueError, sqlite3.OperationalError),
            ConnectionScope(opening, opening_call=_CALL),
        ):
            if block_raises:
                raise ValueError("the block's")
        gc.collect()

    assert _resource_warnings(caught) == []


def test_a_scope_whose_construction_failed_warns_nothing_at_its_destruction() -> None:
    # A destructor that raised would fail the test through pytest's unraisable exceptions.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(TypeError):
            ConnectionScope()  # type: ignore[call-arg]
        gc.collect()

    assert _resource_warnings(caught) == []


def test_each_opening_s_scope_never_entered_names_the_opening_and_its_path(tmp_path: Path) -> None:
    connector = database_connector()
    path = tmp_path / "catalog.db"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        catalog, reader, read_only, in_memory = (
            connector.catalog(path),
            connector.reader(path),
            connector.read_only(path),
            connector.in_memory(),
        )
        del catalog, reader, read_only, in_memory

    assert _resource_warnings(caught) == [
        f"the scope of database({path}) was never entered, so it opened nothing",
        f"the scope of reader({path}) was never entered, so it opened nothing",
        f"the scope of read_only({path}) was never entered, so it opened nothing",
        "the scope of in_memory() was never entered, so it opened nothing",
    ]
