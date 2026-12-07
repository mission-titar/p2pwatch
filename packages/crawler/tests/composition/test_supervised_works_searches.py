"""The searches over the node's aMule client as the node builds them, run by the supervisor.

The works share one simulated time, so these tests run on the virtual-time loop.
"""

import json
import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.application.steps.search_worker import SEARCH_BUDGET_SECONDS
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.composition.work_time_limits import AmuleWorkTimeLimits
from p2pwatch.domain.identifiers import Keyword, NodeId
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.fake_amule_api import FakeAmuleApi
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    open_catalog,
    open_local,
)
from tests.support.application.steps.node_health import build_node_health
from tests.support.composition.supervised_works import (
    amule_api_client,
    build_supervised_works,
)
from tests.support.virtual_time import VirtualLoop

_NODE_ID = NodeId("n1")


@pytest.fixture
def catalog_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_catalog(tmp_path / "catalog.db")
    yield connection
    connection.close()


@pytest.fixture
def local_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_local(tmp_path / "local.db")
    yield connection
    connection.close()


def test_ten_ed2k_keywords_queued_on_the_client_each_search_within_its_time_limit(
    *,
    virtual_loop: VirtualLoop,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    # Each search held for its whole budget; requests bounded at 10 s, so that a limit counting
    # no search ahead on the client would cut the last keywords' searches.
    keywords = [f"keroro {number:02}" for number in range(1, 11)]
    request_bound = timedelta(seconds=10)
    wall_clock = FakeLoopWallClock(virtual_loop)
    monotonic_clock = FakeLoopMonotonicClock(virtual_loop)
    api = FakeAmuleApi(monotonic_clock=monotonic_clock, progress={"state": "running"})
    client = amule_api_client(
        api, wall_clock=wall_clock, request_bound_seconds=request_bound.total_seconds()
    )
    works = build_supervised_works(
        catalog_connection,
        local_connection=local_connection,
        amule_client=client,
        wall_clock=wall_clock,
        monotonic_clock=monotonic_clock,
        keywords=keywords,
        time_limits=AmuleWorkTimeLimits(
            request_bound=request_bound,
            search_budget=timedelta(seconds=SEARCH_BUDGET_SECONDS),
            keywords=[Keyword(keyword) for keyword in keywords],
        ),
    )
    run_state = FakeRunStateStore()
    supervisor_logger = FakeLogger()

    async def supervising_entered_client() -> None:
        async with client:
            supervisor = Supervisor(
                works=works,
                run_state_reader=run_state,
                monotonic_clock=monotonic_clock,
                node_health=build_node_health(),
                node_id=_NODE_ID,
                logger=supervisor_logger,
            )
            await supervisor.supervise()

    virtual_loop.call_later(3000.0, run_state.set_shutdown_requested)
    virtual_loop.run_until_complete(supervising_entered_client())

    ed2k_starts = [
        json.loads(request.content)["query"]
        for _, request in api.calls
        if request.method == "POST"
        and request.url.path == "/api/v1/search"
        and json.loads(request.content)["type"] == "global"
    ]
    # Each keyword in its turn through the queue, at least twice, and no turn cut nor other bug.
    assert len(ed2k_starts) >= 2 * len(keywords)
    assert ed2k_starts == (keywords * 3)[: len(ed2k_starts)]
    assert supervisor_logger.lines == []
