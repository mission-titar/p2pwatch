"""The crawler starts under its node id, re-evaluates the catalog, then runs its works."""

import asyncio
from datetime import timedelta
from typing import Protocol

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_scan_reader import (
    SqliteCatalogScanReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.crawler_lifecycle import CrawlerLifecycle
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.application.steps.work import SupervisedWork, Work
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.events import (
    CrawlerStarted,
    DecisionsRecorded,
    ReevaluationReported,
    ReevaluationSummary,
    TargetTitle,
)
from p2pwatch.domain.observability.notification import (
    CompletedDownload,
    RelayedLogLine,
)
from p2pwatch.domain.observability.notification_sends import notification_service_dependencies
from p2pwatch.domain.observability.notification_service import Audience
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.search.backoff import BackoffKey, BackoffState
from tests.fakes.adapters.driven.fake_backoff_state_store import FakeBackoffStateStore
from tests.fakes.adapters.driven.fake_blocking_monotonic_clock import FakeBlockingMonotonicClock
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_watchdog import FakeLoopWatchdog
from tests.fakes.adapters.driven.fake_notifier import ONE_SERVICE_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch
from tests.support.application.steps.node_health import build_node_health

_NODE_ID = NodeId("titar-node")
_KAD = BackoffKey(client_name=ClientName("amuled"), channel=Channel("kad"))
_POLICY = BackoffPolicy(base_seconds=2.0, cap_seconds=600.0, factor=2.0, jitter_ratio=0.0)
_HASH = "31d6cfe0d16ae931b73c59d7e0c089c0"
_FILENAME = "Keroro N°062A Les demoiselles cambrioleuses.avi"
_COMPLETED = CompletedDownload(
    target_titles=(TargetTitle(target_id=TargetId("062A"), title="t"),),
    filename="Keroro 062.avi",
    node_id=_NODE_ID,
)
_ONLINE = RelayedLogLine(message="online", severity=Severity.INFO, node_id=_NODE_ID)


def _reevaluation_reported(*, judged: int, changed: int) -> ReevaluationReported:
    summary = ReevaluationSummary(files_evaluated=judged, files_skipped=0, rows_written=changed)
    return ReevaluationReported(summary=summary, node_id=_NODE_ID)


class _WorkStarted(Protocol):
    def __call__(self, name: str) -> None: ...


class _WorkWaitingForTheStop(Work):
    """Calls ``on_start`` with its name at its first turn, then waits to be cancelled."""

    def __init__(self, name: str, *, on_start: _WorkStarted) -> None:
        self._name = name
        self._on_start = on_start

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_turn(self) -> None:
        """Waits for nothing: the first turn starts at once."""

    async def run_once(self) -> None:
        self._on_start(self._name)
        await asyncio.Event().wait()


class _WorkLeavingACompletion(_WorkWaitingForTheStop):
    """Calls ``on_start`` at its first turn, leaves a completion's notification as the dispatch
    step does for download tracking, then waits to be cancelled."""

    def __init__(self, name: str, *, on_start: _WorkStarted, outbox: NotificationOutbox) -> None:
        super().__init__(name, on_start=on_start)
        self._outbox = outbox

    async def run_once(self) -> None:
        self._on_start(self._name)
        self._outbox.leave(_COMPLETED, services=[ONE_SERVICE_PER_AUDIENCE[0]])
        await asyncio.Event().wait()


class _WorkWhoseWaitRaises(Work):
    """A work whose wait raises, outside any turn's boundary."""

    def __str__(self) -> str:
        return "search 'keroro' amuled kad"

    async def wait_for_next_turn(self) -> None:
        raise KeyError("backoff")

    async def run_once(self) -> None:
        """Never reached: its wait raises."""


class _Crawl:
    """A ``CrawlerLifecycle`` over its real steps, the stores real, the rest fakes: two works
    record their start, then wait for the stop, unless ``a_wait_raises`` makes them one work
    whose wait raises."""

    def __init__(
        self,
        observation_store: SqliteObservationStore,
        *,
        decision_store: SqliteDecisionStore,
        catalog_scan_reader: SqliteCatalogScanReader,
        engine: MatchingEngine,
        download_enabled: bool = False,
        search_leaves_a_completion: bool = False,
        a_wait_raises: bool = False,
    ) -> None:
        self.steps: list[str] = []
        self.backoff_states_seen_by_works: list[dict[BackoffKey, BackoffState]] = []
        self.dispatch = FakeEventDispatch()
        self.outbox = NotificationOutbox(waker=FakeWaker())
        self.notifier = FakeNotifier()
        self.logger = FakeLogger()
        self.reports = FakeEventDispatch()
        self.run_state = FakeRunStateStore()
        self.fake_time = FakeTime()
        self.backoff_state_store = FakeBackoffStateStore()
        self.backoff = BackoffRegistry(
            _POLICY,
            wall_clock=self.fake_time.wall,
            monotonic_clock=self.fake_time.monotonic,
            jitter_generator=FakeJitterGenerator(),
            backoff_state_reader=self.backoff_state_store,
        )
        self._works_started = 0
        self._both_works_started = asyncio.Event()
        works: tuple[Work, ...] = (
            (_WorkWhoseWaitRaises(),)
            if a_wait_raises
            else (
                _WorkLeavingACompletion("search", on_start=self._work_started, outbox=self.outbox)
                if search_leaves_a_completion
                else _WorkWaitingForTheStop("search", on_start=self._work_started),
                _WorkWaitingForTheStop("status", on_start=self._work_started),
            )
        )
        node_health = build_node_health(dispatch=self.dispatch)
        supervisor = Supervisor(
            works=[SupervisedWork(work=work, time_limit=timedelta(days=1)) for work in works],
            run_state_reader=self.run_state,
            # Its sleeps never end: with instant ones, every time limit would expire at once.
            monotonic_clock=FakeBlockingMonotonicClock(),
            node_health=node_health,
            node_id=_NODE_ID,
            logger=FakeLogger(),
        )
        self.crawler_lifecycle = CrawlerLifecycle(
            node_id=_NODE_ID,
            dispatch=self.dispatch,
            catalog_reevaluator=CatalogReevaluator(
                file_judge=FileJudge(
                    observation_reader=observation_store,
                    decision_writer=decision_store,
                    decision_reader=decision_store,
                    engine=engine,
                    waker=FakeWaker(),
                    dispatch=self.dispatch,
                    wall_clock=self.fake_time.wall,
                    node_id=_NODE_ID,
                ),
                catalog_scan_reader=catalog_scan_reader,
                progress_every_files=200,
                run_state_reader=self.run_state,
                monotonic_clock=self.fake_time.monotonic,
                # Its own: the lifecycle's tests count the events of the start alone.
                dispatch=self.reports,
                node_id=_NODE_ID,
                logger=FakeLogger(),
            ),
            backoff=self.backoff,
            download_enabled=download_enabled,
            supervisor=supervisor,
            notification_senders=[
                NotificationSender(
                    service=service,
                    outbox=self.outbox,
                    notifier=self.notifier,
                    notification_timeout_seconds=5.0,
                    node_health=node_health,
                    service_dependencies=notification_service_dependencies(
                        self.notifier.services(), node_id=_NODE_ID
                    ),
                    logger=FakeLogger(),
                )
                for service in self.notifier.services()
            ],
            loop_watchdog=FakeLoopWatchdog(on_step=self._step),
            logger=self.logger,
        )

    def _step(self, name: str) -> None:
        self.steps.append(f"{name}, {len(self.dispatch.events)} event(s) out")

    def _work_started(self, name: str) -> None:
        self._step(name)
        self.backoff_states_seen_by_works.append(self.backoff.snapshot())
        self._works_started += 1
        if self._works_started == 2:
            self._both_works_started.set()

    async def run_until_a_wait_raises(self) -> None:
        """Runs the crawler, its one work's wait raising."""
        await self.crawler_lifecycle.run(
            arm_shutdown_bound=lambda: self.steps.append("bound armed")
        )

    async def run_until_both_works_start_then_stop(self) -> None:
        """Runs the crawler until both works have started, then stops it."""
        run = asyncio.create_task(
            self.crawler_lifecycle.run(arm_shutdown_bound=lambda: self.steps.append("bound armed"))
        )
        await asyncio.wait_for(self._both_works_started.wait(), 1.0)
        self.run_state.set_shutdown_requested()
        await asyncio.wait_for(run, 1.0)


@pytest.mark.asyncio
async def test_the_crawler_starts_under_its_node_id_then_runs_each_work(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    engine: MatchingEngine,
) -> None:
    crawl = _Crawl(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
    )

    await crawl.run_until_both_works_start_then_stop()

    assert crawl.logger.lines == [
        LoggedLine(level="info", message="crawler started: node_id=titar-node")
    ]
    assert crawl.dispatch.events == [CrawlerStarted(download_enabled=False, node_id=_NODE_ID)]
    assert crawl.steps == [
        "watchdog armed, 0 event(s) out",
        "search, 1 event(s) out",
        "status, 1 event(s) out",
        "bound armed",
        "watchdog disarmed, 1 event(s) out",
    ]
    assert crawl.reports.events == [_reevaluation_reported(judged=0, changed=0)]


@pytest.mark.asyncio
async def test_download_enabled_shows_in_the_start(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    engine: MatchingEngine,
) -> None:
    crawl = _Crawl(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        download_enabled=True,
    )

    await crawl.run_until_both_works_start_then_stop()

    assert crawl.logger.lines == [
        LoggedLine(level="info", message="crawler started: node_id=titar-node"),
        LoggedLine(level="info", message="download enabled: download loop armed"),
    ]
    assert crawl.dispatch.events == [CrawlerStarted(download_enabled=True, node_id=_NODE_ID)]


@pytest.mark.asyncio
async def test_the_catalog_is_re_evaluated_after_the_start_before_the_works(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    engine: MatchingEngine,
) -> None:
    crawl = _Crawl(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
    )
    reported_file = ReportedFile(
        file=FileKey(network=Network.ED2K, native_id=_HASH),
        filename=_FILENAME,
        size_bytes=234_000_000,
        source_count=3,
        keyword=Keyword("keroro"),
    )
    observation_store.record_observation(
        FileObservation(
            reported_file=reported_file,
            observed_at=crawl.fake_time.wall.now(),
            node_id=_NODE_ID,
        )
    )

    await crawl.run_until_both_works_start_then_stop()

    assert crawl.dispatch.events[:1] == [CrawlerStarted(download_enabled=False, node_id=_NODE_ID)]
    decisions = crawl.dispatch.events_of(DecisionsRecorded)
    assert [event.file for event in decisions] == [reported_file.file]
    assert crawl.steps == [
        "watchdog armed, 0 event(s) out",
        "search, 2 event(s) out",
        "status, 2 event(s) out",
        "bound armed",
        "watchdog disarmed, 2 event(s) out",
    ]
    assert crawl.reports.events == [_reevaluation_reported(judged=1, changed=1)]


@pytest.mark.asyncio
async def test_the_backoff_waits_the_previous_run_saved_are_resumed_before_the_works(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    engine: MatchingEngine,
) -> None:
    crawl = _Crawl(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
    )
    started_at = crawl.fake_time.wall.now() - timedelta(seconds=100)
    saved = {_KAD: BackoffState(attempts=1, started_at=started_at, delay=timedelta(seconds=300))}
    crawl.backoff_state_store.set_backoff_states(saved)

    await crawl.run_until_both_works_start_then_stop()

    assert crawl.backoff_states_seen_by_works == [saved, saved]
    assert crawl.backoff.time_until_retry(_KAD) == timedelta(seconds=200)


@pytest.mark.asyncio
async def test_the_notifications_left_at_the_shutdown_are_sent_before_the_run_returns(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    engine: MatchingEngine,
) -> None:
    crawl = _Crawl(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        search_leaves_a_completion=True,
    )

    # No work sends them: the completion and the online one, both left for the shutdown.
    crawl.outbox.leave(_ONLINE, services=[ONE_SERVICE_PER_AUDIENCE[1]])
    await crawl.run_until_both_works_start_then_stop()

    # Each service's sent at once, in no order between them.
    assert sorted(crawl.notifier.calls, key=lambda call: call[0].value) == [
        (Audience.COMMUNITY, _COMPLETED),
        (Audience.OPERATIONS, _ONLINE),
    ]
    outbox = crawl.outbox
    assert [outbox.oldest(service) for service in crawl.notifier.services()] == [None, None]


@pytest.mark.asyncio
async def test_a_raise_leaving_the_run_disarms_the_watchdog(
    *,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    catalog_scan_reader: SqliteCatalogScanReader,
    engine: MatchingEngine,
) -> None:
    crawl = _Crawl(
        observation_store,
        decision_store=decision_store,
        catalog_scan_reader=catalog_scan_reader,
        engine=engine,
        a_wait_raises=True,
    )

    with pytest.RaisesGroup(pytest.RaisesExc(KeyError, match="backoff")):
        await asyncio.wait_for(crawl.run_until_a_wait_raises(), 1.0)

    # The node online out, then the wait's raise leaving the run, no bound armed.
    assert crawl.steps == ["watchdog armed, 0 event(s) out", "watchdog disarmed, 1 event(s) out"]
