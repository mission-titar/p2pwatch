"""The composition's close of a database: on its statement's exit, whatever ends it."""

import asyncio
import sqlite3

import pytest

from p2pwatch.composition.crawler_composition import closing_database

pytestmark = pytest.mark.asyncio


async def test_a_cancel_inside_it_as_the_shutdown_deadline_s_leaves_the_database_closed() -> None:
    database = sqlite3.connect(":memory:")

    with pytest.raises(asyncio.CancelledError):
        async with closing_database(database):
            raise asyncio.CancelledError

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        database.execute("SELECT 1")
