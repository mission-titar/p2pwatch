"""Every work a node builds, as the tests build them, its webui's thread running: for those of what
it sends, a node searching nothing and downloading nothing."""

import sqlite3
from datetime import timedelta
from pathlib import Path

from p2pwatch.adapters.driven.amule_api.amule_api_client import CHANNELS, AmuleApiClient
from p2pwatch.adapters.driven.config.crawler_config import read_matcher_config
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.supervised_works import supervised_works
from p2pwatch.composition.work_time_limits import AmuleWorkTimeLimits
from p2pwatch.domain.crawler_config import HealthConfig
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.observability.notification_sends import notification_service_dependencies
from tests.fakes.adapters.driven.fake_backoff_state_store import FakeBackoffStateStore
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch
from tests.fakes.fake_amule_api import FakeAmuleApi
from tests.support.application.steps.node_health import build_node_health

_AMULED = ClientName("amuled")
_NODE_ID = NodeId("n1")
_MATCHER = Path(__file__).resolve().parents[5] / "deploy" / "matcher.yml"


async def never_relaunched() -> None:
    """The webui's relaunch, which its watch never calls: the webui's thread runs."""


def build_supervised_works(
    catalog_connection: sqlite3.Connection,
    *,
    local_connection: sqlite3.Connection,
    outbox: NotificationOutbox,
    notifier: Notifier,
) -> list[SupervisedWork]:
    """Every work of the node ``n1``, sending ``outbox``'s notifications to each service of
    ``notifier``, one send's timeout 5 s."""
    time, api, dispatch = FakeTime(), FakeAmuleApi(), FakeEventDispatch()
    observation_store = SqliteObservationStore(catalog_connection)
    decision_store = SqliteDecisionStore(catalog_connection)
    backoff_state_store, search_start_store = FakeBackoffStateStore(), FakeSearchStartStore()
    return supervised_works(
        webui_thread_alive=lambda: True,
        relaunch_webui=never_relaunched,
        amule_client=AmuleApiClient(
            "amuled.test",
            client_name=_AMULED,
            port=4711,
            password=api.password,
            timeout_seconds=10.0,
            request_bound_seconds=60.0,
            page_size=500,
            progress_poll_interval=timedelta(seconds=5),
            transport_factory=api.transport,
            monotonic_clock=time.monotonic,
            wall_clock=time.wall,
            search_start_writer=search_start_store,
            search_start_reader=search_start_store,
        ),
        client_name=_AMULED,
        channels=CHANNELS,
        keywords=[],
        download_config=None,
        targets=(),
        catalog_connection=catalog_connection,
        local_connection=local_connection,
        observation_store=observation_store,
        decision_store=decision_store,
        backoff=BackoffRegistry(
            BackoffPolicy(base_seconds=60.0, cap_seconds=600.0, factor=2.0, jitter_ratio=0.0),
            wall_clock=time.wall,
            monotonic_clock=time.monotonic,
            jitter_generator=FakeJitterGenerator(),
            backoff_state_reader=backoff_state_store,
        ),
        backoff_state_writer=backoff_state_store,
        file_judge=FileJudge(
            observation_reader=observation_store,
            decision_writer=decision_store,
            decision_reader=decision_store,
            engine=MatchingEngine(
                read_matcher_config(_MATCHER), targets=(), max_filename_length=4096
            ),
            waker=FakeWaker(),
            dispatch=dispatch,
            wall_clock=time.wall,
            node_id=_NODE_ID,
        ),
        status_reading_writer=InMemoryStatusReadingStore((_AMULED,)),
        node_health=build_node_health(),
        dispatch=dispatch,
        outbox=outbox,
        notifier=notifier,
        service_dependencies=notification_service_dependencies(
            notifier.services(), node_id=_NODE_ID
        ),
        notification_timeout_seconds=5.0,
        waker=FakeWaker(),
        wall_clock=time.wall,
        monotonic_clock=time.monotonic,
        time_limits=AmuleWorkTimeLimits(
            request_bound=timedelta(seconds=60), search_budget=timedelta(seconds=120), keywords=[]
        ),
        health=HealthConfig(
            client_status_interval=timedelta(minutes=1),
            no_progress_alert_after=timedelta(minutes=15),
        ),
        node_id=_NODE_ID,
    )
