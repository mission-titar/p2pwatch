"""The crawler starts under its node id, re-evaluates the catalog, then runs its jobs."""

import asyncio
from datetime import timedelta
from typing import Protocol

import pytest

from p2pwatch.adapters.driven.asyncio_pending_notification_store import (
    AsyncioPendingNotificationStore,
)
from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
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
from p2pwatch.application.steps.file_evaluator import FileEvaluator
from p2pwatch.application.steps.job import Job, SupervisedJob
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.supervisor import Supervisor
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
from p2pwatch.domain.observability.notification_destination import Audience
from p2pwatch.domain.observability.notification_sends import notification_destination_dependencies
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.search.backoff import BackoffKey, BackoffState
from tests.fakes.adapters.driven.fake_backoff_state_store import FakeBackoffStateStore
from tests.fakes.adapters.driven.fake_blocking_monotonic_clock import FakeBlockingMonotonicClock
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_watchdog import FakeLoopWatchdog
from tests.fakes.adapters.driven.fake_notifier import ONE_DESTINATION_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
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


def _reevaluation_reported(*, evaluated: int, changed: int) -> ReevaluationReported:
    summary = ReevaluationSummary(files_evaluated=evaluated, files_skipped=0, rows_written=changed)
    return ReevaluationReported(summary=summary, node_id=_NODE_ID)


class _JobStarted(Protocol):
    def __call__(self, name: str) -> None: ...


class _JobWaitingForTheStop(Job):
    """Calls ``on_start`` with its name at its first iteration, then waits to be cancelled."""

    def __init__(self, name: str, *, on_start: _JobStarted) -> None:
        self._name = name
        self._on_start = on_start

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_iteration(self) -> None:
        """Waits for nothing: the first iteration starts at once."""

    async def run_once(self) -> None:
        self._on_start(self._name)
        await asyncio.Event().wait()


class _JobLeavingACompletion(_JobWaitingForTheStop):
    """Calls ``on_start`` at its first iteration, leaves a completion's notification as the dispatch
    step does for download tracking, then waits to be cancelled."""

    def __init__(
        self, name: str, *, on_start: _JobStarted, outbox: AsyncioPendingNotificationStore
    ) -> None:
        super().__init__(name, on_start=on_start)
        self._outbox = outbox

    async def run_once(self) -> None:
        self._on_start(self._name)
        self._outbox.record_pending(_COMPLETED, destinations=[ONE_DESTINATION_PER_AUDIENCE[0]])
        await asyncio.Event().wait()


class _JobWhoseWaitRaises(Job):
    """A job whose wait raises, outside any iteration's boundary."""

    def __str__(self) -> str:
        return "search 'keroro' amuled kad"

    async def wait_for_next_iteration(self) -> None:
        raise KeyError("backoff")

    async def run_once(self) -> None:
        """Never reached: its wait raises."""


class _Crawl:
    """A ``CrawlerLifecycle`` over its real steps, the stores real, the rest fakes: two jobs
    record their start, then wait for the stop, unless ``a_wait_raises`` makes them one job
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
        self.backoff_states_seen_by_jobs: list[dict[BackoffKey, BackoffState]] = []
        self.dispatch = FakeEventDispatcher()
        self.outbox = AsyncioPendingNotificationStore()
        self.notifier = FakeNotifier()
        self.logger = FakeLogger()
        self.reports = FakeEventDispatcher()
        self.shutdown_request = AsyncioShutdownRequestStore()
        self.fake_time = FakeTime()
        self.backoff_state_store = FakeBackoffStateStore()
        self.backoff = BackoffRegistry(
            _POLICY,
            wall_clock=self.fake_time.wall,
            monotonic_clock=self.fake_time.monotonic,
            jitter_generator=FakeJitterGenerator(),
            backoff_state_reader=self.backoff_state_store,
        )
        self._jobs_started = 0
        self._both_jobs_started = asyncio.Event()
        jobs: tuple[Job, ...] = (
            (_JobWhoseWaitRaises(),)
            if a_wait_raises
            else (
                _JobLeavingACompletion("search", on_start=self._job_started, outbox=self.outbox)
                if search_leaves_a_completion
                else _JobWaitingForTheStop("search", on_start=self._job_started),
                _JobWaitingForTheStop("status", on_start=self._job_started),
            )
        )
        node_health = build_node_health(event_dispatcher=self.dispatch)
        supervisor = Supervisor(
            jobs=[SupervisedJob(job=job, time_limit=timedelta(days=1)) for job in jobs],
            shutdown_request_reader=self.shutdown_request,
            # Its sleeps never end: with instant ones, every time limit would expire at once.
            monotonic_clock=FakeBlockingMonotonicClock(),
            node_health=node_health,
            node_id=_NODE_ID,
            logger=FakeLogger(),
        )
        self.crawler_lifecycle = CrawlerLifecycle(
            node_id=_NODE_ID,
            event_dispatcher=self.dispatch,
            catalog_reevaluator=CatalogReevaluator(
                file_evaluator=FileEvaluator(
                    observation_reader=observation_store,
                    decision_writer=decision_store,
                    decision_reader=decision_store,
                    engine=engine,
                    waker=FakeWaker(),
                    event_dispatcher=self.dispatch,
                    wall_clock=self.fake_time.wall,
                    node_id=_NODE_ID,
                ),
                catalog_scan_reader=catalog_scan_reader,
                progress_every_files=200,
                shutdown_request_reader=self.shutdown_request,
                monotonic_clock=self.fake_time.monotonic,
                # Its own: the lifecycle's tests count the events of the start alone.
                event_dispatcher=self.reports,
                node_id=_NODE_ID,
                logger=FakeLogger(),
            ),
            backoff=self.backoff,
            download_enabled=download_enabled,
            supervisor=supervisor,
            notification_senders=[
                NotificationSender(
                    destination=destination,
                    pending_notification_reader=self.outbox,
                    pending_notification_writer=self.outbox,
                    notifier=self.notifier,
                    notification_timeout_seconds=5.0,
                    node_health=node_health,
                    destination_dependencies=notification_destination_dependencies(
                        self.notifier.destinations(), node_id=_NODE_ID
                    ),
                    logger=FakeLogger(),
                )
                for destination in self.notifier.destinations()
            ],
            loop_watchdog=FakeLoopWatchdog(on_step=self._step),
            logger=self.logger,
        )

    def _step(self, name: str) -> None:
        self.steps.append(f"{name}, {len(self.dispatch.events)} event(s) out")

    def _job_started(self, name: str) -> None:
        self._step(name)
        self.backoff_states_seen_by_jobs.append(self.backoff.snapshot())
        self._jobs_started += 1
        if self._jobs_started == 2:
            self._both_jobs_started.set()

    async def run_until_a_wait_raises(self) -> None:
        """Runs the crawler, its one job's wait raising."""
        await self.crawler_lifecycle.run()

    async def run_until_both_jobs_start_then_stop(self) -> None:
        """Runs the crawler until both jobs have started, then stops it."""
        run = asyncio.create_task(self.crawler_lifecycle.run())
        await asyncio.wait_for(self._both_jobs_started.wait(), 1.0)
        self.shutdown_request.set_shutdown_requested()
        await asyncio.wait_for(run, 1.0)


@pytest.mark.asyncio
async def test_the_crawler_starts_under_its_node_id_then_runs_each_job(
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

    await crawl.run_until_both_jobs_start_then_stop()

    assert crawl.logger.lines == [
        LoggedLine(level="info", message="crawler started: node_id=titar-node")
    ]
    assert crawl.dispatch.events == [CrawlerStarted(download_enabled=False, node_id=_NODE_ID)]
    assert crawl.steps == [
        "watchdog armed, 0 event(s) out",
        "search, 1 event(s) out",
        "status, 1 event(s) out",
        "watchdog disarmed, 1 event(s) out",
    ]
    assert crawl.reports.events == [_reevaluation_reported(evaluated=0, changed=0)]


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

    await crawl.run_until_both_jobs_start_then_stop()

    assert crawl.logger.lines == [
        LoggedLine(level="info", message="crawler started: node_id=titar-node"),
        LoggedLine(level="info", message="download enabled: download jobs armed"),
    ]
    assert crawl.dispatch.events == [CrawlerStarted(download_enabled=True, node_id=_NODE_ID)]


@pytest.mark.asyncio
async def test_the_catalog_is_re_evaluated_after_the_start_before_the_jobs(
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

    await crawl.run_until_both_jobs_start_then_stop()

    assert crawl.dispatch.events[:1] == [CrawlerStarted(download_enabled=False, node_id=_NODE_ID)]
    decisions = crawl.dispatch.events_of(DecisionsRecorded)
    assert [event.file for event in decisions] == [reported_file.file]
    assert crawl.steps == [
        "watchdog armed, 0 event(s) out",
        "search, 2 event(s) out",
        "status, 2 event(s) out",
        "watchdog disarmed, 2 event(s) out",
    ]
    assert crawl.reports.events == [_reevaluation_reported(evaluated=1, changed=1)]


@pytest.mark.asyncio
async def test_the_backoff_waits_the_previous_run_saved_are_resumed_before_the_jobs(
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

    await crawl.run_until_both_jobs_start_then_stop()

    assert crawl.backoff_states_seen_by_jobs == [saved, saved]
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

    # No job sends them: the completion and the online one, both left for the shutdown.
    crawl.outbox.record_pending(_ONLINE, destinations=[ONE_DESTINATION_PER_AUDIENCE[1]])
    await crawl.run_until_both_jobs_start_then_stop()

    # Each destination's sent at once, in no order between them.
    assert sorted(crawl.notifier.calls, key=lambda call: call[0].value) == [
        (Audience.COMMUNITY, _COMPLETED),
        (Audience.OPERATIONS, _ONLINE),
    ]
    outbox = crawl.outbox
    assert [outbox.read_oldest(destination) for destination in crawl.notifier.destinations()] == [
        None,
        None,
    ]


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

    # The node online out, then the wait's raise leaving the run.
    assert crawl.steps == ["watchdog armed, 0 event(s) out", "watchdog disarmed, 1 event(s) out"]
