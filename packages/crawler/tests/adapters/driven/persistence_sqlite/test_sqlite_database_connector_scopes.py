"""A connection scope: opened at its entry, closed at its exit however its block ends."""

import asyncio
import gc
import sqlite3
import warnings
from contextlib import suppress
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.errors import PersistenceError
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    ReadOnlyConnectionScope,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    database_connector,
)


def _resource_warnings(caught: list[warnings.WarningMessage]) -> list[str]:
    return [str(warning.message) for warning in caught if warning.category is ResourceWarning]


def _is_closed(connection: sqlite3.Connection) -> bool:
    try:
        connection.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def test_a_scope_opens_its_connection_at_its_entry(tmp_path: Path) -> None:
    path = tmp_path / "catalog.db"
    scope = database_connector().catalog(path)
    created_before = path.exists()

    with scope:
        assert (created_before, path.exists()) == (False, True)


def test_a_with_closes_its_connection_at_its_end() -> None:
    with database_connector().in_memory() as connection:
        pass

    assert _is_closed(connection)


def test_a_with_closes_its_connection_when_its_block_raises() -> None:
    with (
        pytest.raises(ValueError, match="the block's"),
        database_connector().in_memory() as connection,
    ):
        raise ValueError("the block's")

    assert _is_closed(connection)


@pytest.mark.asyncio
async def test_an_async_with_opens_its_connection_at_its_entry_and_closes_it_at_its_end(
    tmp_path: Path,
) -> None:
    path = tmp_path / "catalog.db"
    scope = database_connector().catalog(path)
    created_before = path.exists()

    async with scope as connection:
        created_inside = path.exists()

    assert (created_before, created_inside, _is_closed(connection)) == (False, True, True)


@pytest.mark.asyncio
async def test_a_cancel_inside_an_async_with_as_the_shutdown_deadline_s_closes_its_connection() -> (
    None
):
    with pytest.raises(asyncio.CancelledError):
        async with database_connector().in_memory() as connection:
            raise asyncio.CancelledError

    assert _is_closed(connection)


def test_a_scope_never_entered_warns_at_its_destruction_naming_its_opening(tmp_path: Path) -> None:
    path = tmp_path / "catalog.db"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        scope = database_connector().catalog(path)
        del scope

    assert (_resource_warnings(caught), path.exists()) == (
        [f"the scope of database({path}) was never entered, so it opened nothing"],
        False,
    )


@pytest.mark.parametrize(
    ("refused", "block_raises"),
    [(False, False), (False, True), (True, False)],
    ids=["its block ends", "its block raises", "its opening raises"],
)
def test_a_scope_entered_warns_nothing_at_its_destruction(
    *, tmp_path: Path, refused: bool, block_raises: bool
) -> None:
    connector = database_connector()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        scope = connector.reader(tmp_path / "absent.db") if refused else connector.in_memory()
        with suppress(ValueError, PersistenceError), scope:
            if block_raises:
                raise ValueError("the block's")
        del scope
        gc.collect()

    assert _resource_warnings(caught) == []


def test_a_scope_whose_construction_failed_warns_nothing_at_its_destruction() -> None:
    # A destructor that raised would fail the test through pytest's unraisable exceptions.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(TypeError):
            ReadOnlyConnectionScope()  # type: ignore[call-arg]
        gc.collect()

    assert _resource_warnings(caught) == []


def test_each_opening_s_scope_never_entered_names_the_opening_and_its_path(tmp_path: Path) -> None:
    connector = database_connector()
    path = tmp_path / "catalog.db"

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        catalog, reader, interruptible_reader, in_memory = (
            connector.catalog(path),
            connector.reader(path),
            connector.interruptible_reader(path),
            connector.in_memory(),
        )
        del catalog, reader, interruptible_reader, in_memory

    assert _resource_warnings(caught) == [
        f"the scope of database({path}) was never entered, so it opened nothing",
        f"the scope of reader({path}) was never entered, so it opened nothing",
        f"the scope of interruptible_reader({path}) was never entered, so it opened nothing",
        "the scope of in_memory() was never entered, so it opened nothing",
    ]
