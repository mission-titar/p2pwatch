"""The crawler starts under its node id, re-evaluates a changed policy, then runs its works."""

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
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.observability_dispatcher import ObservabilityDispatcher
from p2pwatch.application.steps.supervisor import ShutdownBoundArmer, Supervisor
from p2pwatch.application.steps.work import SupervisedWork, Work
from p2pwatch.domain.crawler_function import CrawlerFunction
from p2pwatch.domain.crawler_restart_error import CrawlerRestartError
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observability.events import DownloadCompleted, TargetTitle
from p2pwatch.domain.observability.notification import (
    CompletedDownload,
    RelayedLogLine,
)
from p2pwatch.domain.observability.notification_sends import (
    local_database_dependency,
    notification_service_dependencies,
)
from p2pwatch.domain.observability.policy import Audience
from p2pwatch.domain.observability.severity import Severity
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.search.backoff import BackoffKey, BackoffState
from tests.fakes.adapters.driven.fake_backoff_state_store import FakeBackoffStateStore
from tests.fakes.adapters.driven.fake_blocking_monotonic_clock import FakeBlockingMonotonicClock
from tests.fakes.adapters.driven.fake_held_notifier import FakeHeldNotifier
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_watchdog import FakeLoopWatchdog
from tests.fakes.adapters.driven.fake_notifier import FakeNotifier
from tests.fakes.adapters.driven.fake_policy_fingerprint_store import FakePolicyFingerprintStore
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.composition.fake_restartable_builder import FakeRestartableBuilder
from tests.support.application.steps.node_health import build_node_health
from tests.support.application.steps.observability_dispatcher import ObservabilityOverFakes
from tests.support.virtual_time import VirtualLoop

_FINGERPRINT = "policy-2"
_NODE_ID = NodeId("titar-node")
_KAD = BackoffKey(client_name=ClientName("amuled"), channel=Channel("kad"))
_POLICY = BackoffPolicy(base_seconds=2.0, cap_seconds=600.0, factor=2.0, jitter_ratio=0.0)
_HASH = "31d6cfe0d16ae931b73c59d7e0c089c0"
_FILENAME = "Keroro N°062A Les demoiselles cambrioleuses.avi"
_COMPLETED = DownloadCompleted(
    file=FileKey(network=Network.ED2K, native_id="a" * 32),
    filename="Keroro 062.avi",
    target_titles=(TargetTitle(target_id=TargetId("062A"), title="t"),),
    node_id=_NODE_ID,
)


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
    """Calls ``on_start`` at its first turn, leaves a completion as download tracking does, then
    waits to be cancelled."""

    def __init__(
        self, name: str, *, on_start: _WorkStarted, dispatcher: ObservabilityDispatcher
    ) -> None:
        super().__init__(name, on_start=on_start)
        self._dispatcher = dispatcher

    async def run_once(self) -> None:
        self._on_start(self._name)
        await self._dispatcher.dispatch(_COMPLETED)
        await asyncio.Event().wait()


class _WorkRaising(Work):
    """Waits a second before each turn, the first included, then raises a bug."""

    def __str__(self) -> str:
        return "search 'keroro' amuled kad"

    async def wait_for_next_turn(self) -> None:
        await asyncio.sleep(1.0)  # noqa: TID251

    async def run_once(self) -> None:
        raise KeyError("results")


class _Crawl:
    """A ``CrawlerLifecycle`` over its real steps, the stores real, the rest fakes: two works
    record their start, then wait for the stop; the supervisor sleeps on ``supervisor_clock``,
    by default never waking."""

    def __init__(
        self,
        observation_store: SqliteObservationStore,
        *,
        decision_store: SqliteDecisionStore,
        catalog_scan_reader: SqliteCatalogScanReader,
        engine: MatchingEngine,
        stored_fingerprint: str | None = _FINGERPRINT,
        download_enabled: bool = False,
        search_leaves_a_completion: bool = False,
        supervisor_clock: MonotonicClock | None = None,
        notifier: FakeNotifier | None = None,
    ) -> None:
        self.steps: list[str] = []
        self.backoff_states_seen_by_works: list[dict[BackoffKey, BackoffState]] = []
        self.observability = ObservabilityOverFakes()
        self.notifier = notifier or FakeNotifier()
        self.fingerprints = FakePolicyFingerprintStore(stored_fingerprint=stored_fingerprint)
        self.logger = FakeLogger()
        self.reevaluation = ObservabilityOverFakes()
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
        self._works = [
            SupervisedWork(work=work, time_limit=timedelta(days=1), function=None)
            for work in (
                _WorkLeavingACompletion(
                    "search", on_start=self._work_started, dispatcher=self.observability.dispatcher
                )
                if search_leaves_a_completion
                else _WorkWaitingForTheStop("search", on_start=self._work_started),
                _WorkWaitingForTheStop("status", on_start=self._work_started),
            )
        ]
        node_health = build_node_health(observability_dispatcher=self.observability.dispatcher)
        local_database = local_database_dependency(node_id=_NODE_ID)
        self._supervisor = Supervisor(
            run_state_reader=self.run_state,
            # Its sleeps never end: with instant ones, every time limit would expire at once.
            monotonic_clock=supervisor_clock or FakeBlockingMonotonicClock(),
            node_health=node_health,
            node_id=_NODE_ID,
            logger=FakeLogger(),
        )
        self.crawler_lifecycle = CrawlerLifecycle(
            node_id=_NODE_ID,
            observability_dispatcher=self.observability.dispatcher,
            catalog_reevaluator=CatalogReevaluator(
                policy_fingerprint=_FINGERPRINT,
                policy_fingerprint_reader=self.fingerprints,
                policy_fingerprint_writer=self.fingerprints,
                file_judge=FileJudge(
                    observation_reader=observation_store,
                    decision_writer=decision_store,
                    decision_reader=decision_store,
                    engine=engine,
                    waker=FakeWaker(),
                    observability_dispatcher=self.observability.dispatcher,
                    wall_clock=self.fake_time.wall,
                    node_id=_NODE_ID,
                ),
                catalog_scan_reader=catalog_scan_reader,
                progress_every_files=200,
                run_state_reader=self.run_state,
                monotonic_clock=self.fake_time.monotonic,
                # Its own: the lifecycle's tests count the events of the start alone.
                observability_dispatcher=self.reevaluation.dispatcher,
                node_id=_NODE_ID,
                logger=FakeLogger(),
            ),
            backoff=self.backoff,
            download_enabled=download_enabled,
            supervisor=self._supervisor,
            notification_senders=[
                NotificationSender(
                    service=service,
                    outbox=self.observability.outbox,
                    notifier=self.notifier,
                    notification_timeout_seconds=5.0,
                    node_health=node_health,
                    service_dependencies=notification_service_dependencies(
                        self.notifier.services(), node_id=_NODE_ID
                    ),
                    local_database=local_database,
                    logger=FakeLogger(),
                )
                for service in self.notifier.services()
            ],
            loop_watchdog=FakeLoopWatchdog(on_step=self._step),
            logger=self.logger,
        )

    def _step(self, name: str) -> None:
        self.steps.append(f"{name}, {len(self.observability.logger.lines)} event(s) out")

    def _work_started(self, name: str) -> None:
        self._step(name)
        self.backoff_states_seen_by_works.append(self.backoff.snapshot())
        self._works_started += 1
        if self._works_started == 2:
            self._both_works_started.set()

    async def run_a_client_buggy_at_every_turn(
        self, *, arm_shutdown_bound: ShutdownBoundArmer = lambda: None
    ) -> None:
        """Builds a client whose one work raises at every turn, then runs the crawler, a graceful
        shutdown requested at 2000 s."""
        asyncio.get_running_loop().call_later(2000.0, self.run_state.set_shutdown_requested)
        works = [
            SupervisedWork(
                work=_WorkRaising(), time_limit=timedelta(days=1), function=CrawlerFunction.CRAWL
            )
        ]
        await self._supervisor.build_first(FakeRestartableBuilder(works_over=lambda _: works))
        await self.crawler_lifecycle.run(arm_shutdown_bound=arm_shutdown_bound)

    async def run_until_both_works_start_then_stop(self) -> None:
        """Builds the one object the two works are over, runs the crawler until both have started,
        then stops it."""
        await self._supervisor.build_first(FakeRestartableBuilder(works_over=lambda _: self._works))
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
    assert crawl.observability.notifications == [
        (
            Audience.OPERATIONS,
            RelayedLogLine(
                message="🟢 node online (download off)",
                severity=Severity.INFO,
                node_id=_NODE_ID,
            ),
        )
    ]
    assert crawl.steps == [
        "watchdog armed, 0 event(s) out",
        "search, 1 event(s) out",
        "status, 1 event(s) out",
        "bound armed",
        "watchdog disarmed, 1 event(s) out",
    ]
    assert crawl.reevaluation.logger.lines == [
        LoggedLine(level="info", message="Reevaluation: not needed, policy unchanged")
    ]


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
    assert crawl.observability.notifications == [
        (
            Audience.OPERATIONS,
            RelayedLogLine(
                message="🟢 node online (download on)",
                severity=Severity.INFO,
                node_id=_NODE_ID,
            ),
        )
    ]


@pytest.mark.asyncio
async def test_a_changed_policy_is_re_evaluated_after_the_start(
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
        stored_fingerprint="policy-1",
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

    assert [line.message for line in crawl.observability.logger.lines] == [
        "🟢 node online (download off)",
        f"decisions for {_FILENAME} ({_HASH}): 062A none → download",
    ]
    assert crawl.steps == [
        "watchdog armed, 0 event(s) out",
        "search, 2 event(s) out",
        "status, 2 event(s) out",
        "bound armed",
        "watchdog disarmed, 2 event(s) out",
    ]
    assert crawl.fingerprints.stored_fingerprint == _FINGERPRINT
    assert crawl.reevaluation.logger.lines == [
        LoggedLine(level="info", message="Reevaluation: 1 files judged, 1 decisions changed")
    ]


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

    # No work sends them: the node online, then the completion, both left for the shutdown.
    await crawl.run_until_both_works_start_then_stop()

    # Each service's sent at once, in no order between them.
    assert sorted(crawl.notifier.calls, key=lambda call: call[0].value) == [
        (
            Audience.COMMUNITY,
            CompletedDownload(
                target_titles=(TargetTitle(target_id=TargetId("062A"), title="t"),),
                filename="Keroro 062.avi",
                node_id=_NODE_ID,
            ),
        ),
        (
            Audience.OPERATIONS,
            RelayedLogLine(
                message="🟢 node online (download off)", severity=Severity.INFO, node_id=_NODE_ID
            ),
        ),
    ]
    assert crawl.observability.outbox_store.read_pending_notifications() == ()


def test_a_function_lost_has_its_alert_sent_local_db_refusing_then_raises_its_error(
    virtual_loop: VirtualLoop,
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
        supervisor_clock=FakeLoopMonotonicClock(virtual_loop),
    )
    crawl.observability.outbox_store.writes_fail = True

    with pytest.raises(CrawlerRestartError, match="^the crawl lost after 3 rebuilds$"):
        virtual_loop.run_until_complete(crawl.run_a_client_buggy_at_every_turn())

    online = ("🟢 node online (download off)", None)
    unrepaired = (
        "client amuled: search 'keroro' amuled kad still failing after 3 rebuilds",
        "cause: a bug of its own, or a shared state a crawler restart would renew",
    )
    lost = ("the crawl lost: every search failing after 3 rebuilds", "impact: the crawler restarts")
    not_saved = ("notifications not saved in local.db", "impact: lost at the next restart")
    # Sent before the exit from memory, no save of the outbox ever having gone through: the
    # third send records the third save refused.
    assert crawl.notifier.calls == [
        (
            Audience.OPERATIONS,
            RelayedLogLine(message=message, detail=detail, severity=s, node_id=_NODE_ID),
        )
        for (message, detail), s in [
            (online, Severity.INFO),
            (unrepaired, Severity.WARNING),
            (lost, Severity.WARNING),
            (not_saved, Severity.WARNING),
        ]
    ]
    assert crawl.observability.outbox_store.read_pending_notifications() == ()


def test_a_function_lost_disarms_the_watchdog_as_its_error_leaves_the_run(
    virtual_loop: VirtualLoop,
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
        supervisor_clock=FakeLoopMonotonicClock(virtual_loop),
    )

    with pytest.raises(CrawlerRestartError):
        virtual_loop.run_until_complete(crawl.run_a_client_buggy_at_every_turn())

    # The node online, the object left unrepaired, the function lost.
    assert crawl.steps == ["watchdog armed, 0 event(s) out", "watchdog disarmed, 3 event(s) out"]


def test_a_deadline_cutting_the_drain_of_a_function_lost_keeps_its_error(
    virtual_loop: VirtualLoop,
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
        supervisor_clock=FakeLoopMonotonicClock(virtual_loop),
        notifier=FakeHeldNotifier(),
    )

    async def run_within_a_bound() -> None:
        # As the composition's: armed when the supervision ends, it cuts the held send 1 s later.
        async with asyncio.timeout(None) as bound:
            await crawl.run_a_client_buggy_at_every_turn(
                arm_shutdown_bound=lambda: bound.reschedule(virtual_loop.time() + 1.0)
            )

    with pytest.raises((CrawlerRestartError, TimeoutError)) as raised:
        virtual_loop.run_until_complete(run_within_a_bound())

    assert str(raised.value) == "the crawl lost after 3 rebuilds"
