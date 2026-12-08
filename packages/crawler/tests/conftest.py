import asyncio
import faulthandler
from collections.abc import Iterator
from random import Random

import pytest
import pytest_asyncio

# pytest rewrites the asserts of test modules only, and the contracts' run through their subclasses.
pytest.register_assert_rewrite("tests.contracts")

pytest_plugins = [
    "pytester",
    "tests.support.adapters.driven.amule_api.entered_clients",
    "tests.support.adapters.driven.persistence_sqlite.migrated_databases",
    "tests.support.virtual_time",
]


@pytest.fixture(autouse=True)
def last_resort_cancelled() -> Iterator[None]:
    """A crawl leaves its last resort armed for its process's end to cancel, and pytest's outlives
    it: without this, a test running past the stop's deadline plus its margin ends the session."""
    yield
    faulthandler.cancel_dump_traceback_later()


@pytest.fixture
def randomness(request: pytest.FixtureRequest) -> Random:
    """The test's draws, the same on every run: a ``str`` seed is hashed by SHA-512, never by
    ``hash``, which ``PYTHONHASHSEED`` salts."""
    return Random(request.node.nodeid)


@pytest_asyncio.fixture
async def running_loop() -> asyncio.AbstractEventLoop:
    """The test's running loop, for a sync fixture: mypy rejects an async contract override."""
    return asyncio.get_running_loop()
