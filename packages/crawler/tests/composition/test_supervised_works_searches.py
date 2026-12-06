"""The searches over the node's aMule client as the node builds them, run by the supervisor.

The works share one simulated time, so these tests run on the virtual-time loop.
"""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import CHANNELS, AmuleApiClient
from p2pwatch.adapters.driven.config.crawler_config import read_matcher_config, read_targets
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.search_worker import SEARCH_BUDGET_SECONDS
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.supervised_works import supervised_works
from p2pwatch.composition.work_time_limits import AmuleWorkTimeLimits
from p2pwatch.domain.crawler_config import HealthConfig
from p2pwatch.domain.identifiers import ClientName, Keyword, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from tests.fakes.adapters.driven.fake_backoff_state_store import FakeBackoffStateStore
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_notifier import FakeNotifier
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch
from tests.fakes.fake_amule_api import PASSWORD, FakeAmuleApi
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_opener import (
    open_catalog,
    open_local,
)
from tests.support.application.steps.node_health import build_node_health
from tests.support.composition.supervised_works import never_relaunched
from tests.support.virtual_time import VirtualLoop

_AMULED = ClientName("amuled")
_NODE_ID = NodeId("n1")
_MATCHER = Path(__file__).resolve().parents[4] / "deploy" / "matcher.yml"
_TARGETS = Path(__file__).resolve().parents[1] / "fixtures" / "golden_targets.yaml"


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


def _works(
    catalog_connection: sqlite3.Connection,
    *,
    local_connection: sqlite3.Connection,
    client: AmuleApiClient,
    keywords: Sequence[str],
    request_bound: timedelta,
    wall_clock: WallClock,
    monotonic_clock: MonotonicClock,
) -> list[SupervisedWork]:
    """The works over ``client``, named ``amuled``, as the composition builds them, downloading
    nothing, its webui's thread running, sending to no service."""
    observation_store = SqliteObservationStore(catalog_connection)
    decision_store = SqliteDecisionStore(catalog_connection)
    dispatch = FakeEventDispatch()
    backoff_state_store = FakeBackoffStateStore()
    backoff = BackoffRegistry(
        BackoffPolicy(base_seconds=60.0, cap_seconds=600.0, factor=2.0, jitter_ratio=0.0),
        wall_clock=wall_clock,
        monotonic_clock=monotonic_clock,
        jitter_generator=FakeJitterGenerator(),
        backoff_state_reader=backoff_state_store,
    )
    file_judge = FileJudge(
        observation_reader=observation_store,
        decision_writer=decision_store,
        decision_reader=decision_store,
        engine=MatchingEngine(
            read_matcher_config(_MATCHER), targets=read_targets(_TARGETS), max_filename_length=4096
        ),
        waker=FakeWaker(),
        dispatch=dispatch,
        wall_clock=wall_clock,
        node_id=_NODE_ID,
    )
    return supervised_works(
        webui_thread_alive=lambda: True,
        relaunch_webui=never_relaunched,
        amule_client=client,
        client_name=_AMULED,
        channels=CHANNELS,
        keywords=keywords,
        download_config=None,
        targets=read_targets(_TARGETS),
        catalog_connection=catalog_connection,
        local_connection=local_connection,
        observation_store=observation_store,
        decision_store=decision_store,
        backoff=backoff,
        backoff_state_writer=backoff_state_store,
        file_judge=file_judge,
        status_reading_writer=InMemoryStatusReadingStore((_AMULED,)),
        node_health=build_node_health(),
        dispatch=dispatch,
        outbox=NotificationOutbox(waker=FakeWaker()),
        notifier=FakeNotifier(()),
        service_dependencies={},
        notification_timeout_seconds=5.0,
        waker=FakeWaker(),
        wall_clock=wall_clock,
        monotonic_clock=monotonic_clock,
        time_limits=AmuleWorkTimeLimits(
            request_bound=request_bound,
            search_budget=timedelta(seconds=SEARCH_BUDGET_SECONDS),
            keywords=[Keyword(keyword) for keyword in keywords],
        ),
        health=HealthConfig(
            client_status_interval=timedelta(minutes=1),
            no_progress_alert_after=timedelta(minutes=15),
        ),
        node_id=_NODE_ID,
    )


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
    search_start_store = FakeSearchStartStore()
    client = AmuleApiClient(
        "amuled.test",
        client_name=_AMULED,
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=request_bound.total_seconds(),
        page_size=500,
        progress_poll_interval=timedelta(seconds=5),
        monotonic_clock=monotonic_clock,
        wall_clock=wall_clock,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
        transport_factory=api.transport,
    )
    works = _works(
        catalog_connection,
        local_connection=local_connection,
        client=client,
        keywords=keywords,
        request_bound=request_bound,
        wall_clock=wall_clock,
        monotonic_clock=monotonic_clock,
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
            await supervisor.supervise(arm_shutdown_bound=lambda: None)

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
