"""The searches over the node's aMule client as the crawl's composer builds them, run by its
supervisor.

The jobs share one simulated time, so these tests run on the virtual-time loop.
"""

import json
import logging
import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.application.steps.supervisor import Supervisor
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.fake_amule_api import FakeAmuleApi
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    local_scope,
)
from tests.support.composition.crawl_composer import (
    amule_api_client,
    build_crawl_composer,
    loaded_config,
    supervise,
)
from tests.support.virtual_time import running_virtual_loop


@pytest.fixture
def catalog_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with catalog_scope(tmp_path / "catalog.db") as connection:
        yield connection


@pytest.fixture
def local_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with local_scope(tmp_path / "local.db") as connection:
        yield connection


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_ten_ed2k_keywords_queued_on_the_client_each_search_within_its_time_limit(
    *,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger=Supervisor.__module__)
    loop = running_virtual_loop()
    # Each search held for its whole budget; requests bounded at 10 s, so that a limit counting
    # no search ahead on the client would cut the last keywords' searches.
    keywords = [f"keroro {number:02}" for number in range(1, 11)]
    request_bound = timedelta(seconds=10)
    api = FakeAmuleApi(monotonic_clock=FakeLoopMonotonicClock(loop), progress={"state": "running"})
    client = amule_api_client(
        api,
        wall_clock=FakeLoopWallClock(loop),
        request_bound_seconds=request_bound.total_seconds(),
    )
    shutdown_request = AsyncioShutdownRequestStore()
    composer = build_crawl_composer(
        loop,
        catalog=catalog_connection,
        local=local_connection,
        amule_client=client,
        config=loaded_config(keywords=keywords),
        shutdown_request=shutdown_request,
    )

    loop.call_later(3000.0, shutdown_request.set_shutdown_requested)
    await supervise(composer, client=client)

    ed2k_starts = [
        json.loads(request.content)["query"]
        for _, request in api.calls
        if request.method == "POST"
        and request.url.path == "/api/v1/search"
        and json.loads(request.content)["type"] == "global"
    ]
    # Each keyword in sequence through the queue, at least twice, and no iteration cut nor other
    # bug.
    assert len(ed2k_starts) >= 2 * len(keywords)
    assert ed2k_starts == (keywords * 3)[: len(ed2k_starts)]
    assert [record for record in caplog.records if record.name == Supervisor.__module__] == []
