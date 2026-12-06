"""Download and source tracking over the node's aMule client, from the download steps built once."""

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.config.crawler_config import read_targets
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.steps.function_progress import FunctionProgress
from p2pwatch.composition.amule_client_works import DownloadSteps
from p2pwatch.domain.crawler_config import DownloadConfig
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.watched_function import WatchedDownloads
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch
from tests.fakes.fake_amule_api import FakeAmuleApi
from tests.support.adapters.driven.amule_api.entered_clients import EnterClient
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_opener import (
    open_catalog,
    open_local,
)
from tests.support.application.steps.node_health import build_node_health

pytestmark = pytest.mark.asyncio

_AMULED = ClientName("amuled")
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


async def test_tracking_over_a_client_cut_at_the_limit_given_each_download_round_its_progress(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
    enter: EnterClient,
) -> None:
    time = FakeTime()
    api = FakeAmuleApi()
    search_start_store = FakeSearchStartStore()
    client = await enter(
        AmuleApiClient(
            "amuled.test",
            client_name=_AMULED,
            port=4711,
            password=api.password,
            timeout_seconds=10.0,
            request_bound_seconds=60.0,
            page_size=500,
            progress_poll_interval=timedelta(seconds=5),
            transport_factory=api.transport,
            monotonic_clock=api.monotonic_clock,
            wall_clock=time.wall,
            search_start_writer=search_start_store,
            search_start_reader=search_start_store,
        )
    )
    download_steps = DownloadSteps(
        DownloadConfig(
            poll_interval_seconds=30.0,
            min_free_bytes=0,
            lost_after=timedelta(days=1),
            output_directory=str(tmp_path),
            reappeared_after=timedelta(hours=12),
            sources_interval=timedelta(minutes=5),
        ),
        client_name=_AMULED,
        targets=read_targets(_TARGETS),
        local_connection=local_connection,
        catalog_connection=catalog_connection,
        observation_store=SqliteObservationStore(catalog_connection),
        decision_store=SqliteDecisionStore(catalog_connection),
        waker=FakeWaker(),
        wall_clock=time.wall,
        monotonic_clock=time.monotonic,
        dispatch=FakeEventDispatch(),
        node_health=build_node_health(),
        node_id=NodeId("n1"),
    )
    function_progress = FunctionProgress(monotonic_clock=time.monotonic)

    works = download_steps.works_over(
        client, time_limit=timedelta(minutes=7), function_progress=function_progress
    )
    await works[0].work.run_once()
    time.advance(timedelta(minutes=1))

    assert [(str(supervised.work), supervised.time_limit) for supervised in works] == [
        ("download tracking amuled", timedelta(minutes=7)),
        ("source tracking amuled", timedelta(minutes=7)),
    ]
    downloads = WatchedDownloads(client_name=_AMULED)
    assert function_progress.time_without_progress(downloads) == timedelta(minutes=1)
