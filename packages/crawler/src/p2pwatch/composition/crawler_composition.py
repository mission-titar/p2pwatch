"""Composition root: loads the config, assembles the crawler it describes, then runs it.

COMPOSITION ring (the only one allowed to import adapters AND application). Builds:
- ONE ``SqliteObservationStore`` + ``SqliteCatalogScanReader``, ``SqliteDecisionStore``,
  ``SqliteNodeIdStore``, ``SqliteBackoffStateStore`` and ``SqliteSearchStartStore``
  (each built once), connections opened by the ``SqliteDatabaseOpener``
  (migrations applied at startup, a failed one stopping the start).
- the ``MatchingEngine`` (once),
- ONE ``AmuleApiClient`` on the one amuled the core drives, logged in at the start and out at the
  unwind, whose session every work over it shares, those works built by ``supervised_works``.
- ONE ``UvicornServerThread`` at a time serving the webui, which ``ServedWebui`` holds from the
  start, relaunched by its watch, and stops at the unwind.
- ONE ``AppriseNotifier`` for the works sending the outbox's notifications through it, one per
  service, and one for the lifecycle's last sends at the shutdown.
The ``Supervisor`` runs every work, the webui's thread watch first, and counts their bugs.

Works: one search per channel and keyword (``KeywordSearch``), the status watcher, download and
source tracking when configured, the stall watch, the webui's thread watch, and the
notifications' sending when a service is configured, which ``CrawlerLifecycle`` runs until
``PosixProcess`` or the webui requests the shutdown.
OBSERVABLE & BOUNDED shutdown (spec §6): long-lived resources, entered in one ``async with``, are
closed by it in the reverse order AFTER the full unwind of the works (no worker can write anymore),
all within ``shutdown_deadline_seconds``, past which the last resort exits the process
``CLOSE_TIMEOUT_SECONDS`` later.
"""

import asyncio
import ctypes
import faulthandler
import logging
import sqlite3
import sys
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from importlib.metadata import version
from pathlib import Path, PurePath

import apprise
import httpx

import p2pwatch.adapters.driving.webui
from p2pwatch.adapters.driven.amule_api.amule_api_client import CHANNELS, AmuleApiClient
from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_run_state_store import AsyncioRunStateStore
from p2pwatch.adapters.driven.asyncio_waker import AsyncioWaker
from p2pwatch.adapters.driven.config.crawler_config import load_config
from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from p2pwatch.adapters.driven.glibc_memory_releaser import GlibcMemoryReleaser
from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.observability.apprise_notifier import AppriseNotifier
from p2pwatch.adapters.driven.persistence_sqlite.errors import OpeningInterruptedError
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_backoff_state_store import (
    SqliteBackoffStateStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_file_reader import (
    SqliteCatalogFileReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_scan_reader import (
    SqliteCatalogScanReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_coverage_reader import SqliteCoverageReader
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_opener import (
    ShutdownCheck,
    SqliteDatabaseOpener,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_id_store import SqliteNodeIdStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_state_reader import (
    SqliteNodeStateReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    SqlitePreMigrationCopier,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_search_start_store import (
    SqliteSearchStartStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_reader import SqliteSourceReader
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_sql_executor import SqliteSqlExecutor
from p2pwatch.adapters.driven.persistence_sqlite.thread_read_connections import (
    ThreadReadConnections,
)
from p2pwatch.adapters.driven.random_jitter_generator import RandomJitterGenerator
from p2pwatch.adapters.driven.shutil_free_space_meter import ShutilFreeSpaceMeter
from p2pwatch.adapters.driven.stdlib_logger import StdlibLogger
from p2pwatch.adapters.driven.system_wall_clock import SystemWallClock
from p2pwatch.adapters.driven.threading_ticker import ThreadingTicker
from p2pwatch.adapters.driven.uuid4_node_id_generator import Uuid4NodeIdGenerator
from p2pwatch.adapters.driving.process.posix_process import PosixProcess
from p2pwatch.adapters.driving.webui.app import build_app as build_webui_app
from p2pwatch.adapters.driving.webui.uvicorn_server_thread import UvicornServerThread
from p2pwatch.application.crawler_lifecycle import CrawlerLifecycle
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.ports.driving.crawler_runner import CrawlerRunner
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.backoff_saver import BackoffSaver
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.application.steps.cataloguer import Cataloguer
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.node_id_resolver import NodeIdResolver
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.observability_dispatcher import (
    EventDispatch,
    ObservabilityDispatcher,
)
from p2pwatch.application.steps.search_worker import SEARCH_BUDGET_SECONDS
from p2pwatch.application.steps.supervisor import ShutdownBoundArmer, Supervisor
from p2pwatch.application.steps.webui_thread_watch import WebuiThreadWatch
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.application.use_cases.describe_file import DescribeFile
from p2pwatch.application.use_cases.describe_health import DescribeHealth
from p2pwatch.application.use_cases.describe_node import DescribeNode
from p2pwatch.application.use_cases.describe_source import DescribeSource
from p2pwatch.application.use_cases.describe_source_name import DescribeSourceName
from p2pwatch.application.use_cases.list_files import ListFiles
from p2pwatch.application.use_cases.list_node_metrics import ListNodeMetrics
from p2pwatch.application.use_cases.list_sources import ListSources
from p2pwatch.application.use_cases.request_shutdown import RequestShutdown
from p2pwatch.application.use_cases.run_console_query import RunConsoleQuery
from p2pwatch.application.use_cases.summarize_crawl import SummarizeCrawl
from p2pwatch.composition.amule_client_works import DownloadSteps
from p2pwatch.composition.notification_sending import notification_sending
from p2pwatch.composition.served_webui import serve_webui
from p2pwatch.composition.supervised_works import supervised_works
from p2pwatch.composition.work_time_limits import TIME_LIMIT_MARGIN, AmuleWorkTimeLimits
from p2pwatch.domain.console_query import ConsoleDatabase
from p2pwatch.domain.crawler_config import CrawlerConfig, LoadedConfig, ObservabilityConfig
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.identifiers import ClientName, Keyword, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.matching_read import MatchingExplainer
from p2pwatch.domain.observability.notification_sends import notification_service_dependencies
from p2pwatch.domain.observability.notification_service import NotificationService
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError

_logger = logging.getLogger(__name__)

# The label of the one client a node drives: crawler.yml has no key to name it.
_AMULE_CLIENT_NAME = ClientName("amuled")
_AMULE_API_TIMEOUT_SECONDS = 10.0
# httpx bounds each phase alone, so a server trickling its answer would hold a request for ever.
_AMULE_API_REQUEST_BOUND_SECONDS = 60.0
# Rows asked for per list request. Every list route caps at 100 when `limit` is omitted, which
# would silently truncate the shared-file sweep completion detection depends on (§7.5).
_AMULE_API_PAGE_SIZE = 500
# How often a search's progress is read: local traffic with our own daemon.
_AMULE_API_PROGRESS_POLL_INTERVAL = timedelta(seconds=5)
_WEBUI_START_TIMEOUT_SECONDS = 5.0
# uvicorn polls ``should_exit`` every 0.1 s, so the join normally returns well within its bound.
_WEBUI_JOIN_TIMEOUT_SECONDS = 5.0
# How many SQLite VM steps the SQL console runs between two checks of its query budget.
_CONSOLE_BUDGET_CHECK_INSTRUCTIONS = 1000
# A longer filename is never matched: it bounds the matching's cost on what a peer advertises.
_MAX_FILENAME_LENGTH = 4096
# The close left once the shutdown deadline fired, the webui's join, the logout, the databases, past
# which the last resort exits the process: Docker's 30 s grace leaves 5 s past the longest deadline.
CLOSE_TIMEOUT_SECONDS = 5.0
# One INFO progress line per this many files, so a long sweep visibly advances.
_REEVALUATION_PROGRESS_EVERY_FILES = 200
# The time limits' margin, past which a turn is cut anyway: 30 beats of 10 s before it fires.
_LOOP_WATCHDOG_TIMEOUT = TIME_LIMIT_MARGIN
_LOOP_WATCHDOG_BEAT = timedelta(seconds=10)


def _print_progress(message: str) -> None:
    """Human shutdown line on stderr (spec §6: observable progress, outside logging)."""
    print(message, file=sys.stderr, flush=True)


@asynccontextmanager
async def shutdown_bound(
    *,
    deadline_seconds: float,
    close_margin_seconds: float,
    exit_timer: FaulthandlerExitTimer,
) -> AsyncIterator[ShutdownBoundArmer]:
    """Cut ``deadline_seconds`` after armed by ``ShutdownDeadlineError``, and the process by
    ``exit_timer`` ``close_margin_seconds`` later, unless all it holds has closed by then."""
    loop = asyncio.get_running_loop()

    def arm() -> None:
        timeout.reschedule(loop.time() + deadline_seconds)
        exit_timer.exit_after(timedelta(seconds=deadline_seconds + close_margin_seconds))

    try:
        async with asyncio.timeout(None) as timeout:
            yield arm
    except TimeoutError as error:
        if not timeout.expired():
            raise
        raise ShutdownDeadlineError(f"cut after {deadline_seconds:g} s") from error
    finally:
        exit_timer.cancel()


@asynccontextmanager
async def _closing(connection: sqlite3.Connection) -> AsyncIterator[sqlite3.Connection]:
    """``contextlib.closing`` for an ``async with``, which takes no synchronous context manager."""
    try:
        yield connection
    finally:
        connection.close()


def _backoff_policy(config: CrawlerConfig) -> BackoffPolicy:
    """Unpacks the backoff config into primitives for the application (dependency rule)."""
    backoff = config.search.backoff
    return BackoffPolicy(
        base_seconds=backoff.base_seconds,
        cap_seconds=backoff.cap_seconds,
        factor=backoff.factor,
        jitter_ratio=backoff.jitter_ratio,
    )


@dataclass(kw_only=True, frozen=True)
class _Observability:
    """The node's id and what tells how it runs: its events' dispatch, its health, the notifier of
    its services, and what the webui reads in memory, such as the open alerts."""

    node_id: NodeId
    dispatch: EventDispatch
    node_health: NodeHealth
    outbox: NotificationOutbox
    notifier: AppriseNotifier
    service_parts: Mapping[NotificationService, ExternalDependency]
    node_metric_store: InMemoryNodeMetricStore
    open_alert_store: InMemoryOpenAlertStore
    status_reading_store: InMemoryStatusReadingStore


class CrawlerComposition(CrawlerRunner):
    """Loads the config, then assembles and runs the crawler it describes (composition root)."""

    def __init__(
        self,
        *,
        webui_address: tuple[str, int],
        amule_api_address: tuple[str, int],
        env: Mapping[str, str],
        root_logger: logging.Logger,
    ) -> None:
        self._webui_address = webui_address
        self._amule_api_address = amule_api_address
        self._env = env
        self._root_logger = root_logger

    def _amule_api_client(
        self,
        crawler_config: CrawlerConfig,
        *,
        monotonic_clock: MonotonicClock,
        wall_clock: WallClock,
        search_start_store: SqliteSearchStartStore,
    ) -> AmuleApiClient:
        """The node's one session on amuled, spacing its first searches from the latest starts
        ``search_start_store`` kept, the previous run's included."""
        host, port = self._amule_api_address
        return AmuleApiClient(
            host,
            client_name=_AMULE_CLIENT_NAME,
            port=port,
            password=crawler_config.amule_api_password,
            timeout_seconds=_AMULE_API_TIMEOUT_SECONDS,
            request_bound_seconds=_AMULE_API_REQUEST_BOUND_SECONDS,
            page_size=_AMULE_API_PAGE_SIZE,
            progress_poll_interval=_AMULE_API_PROGRESS_POLL_INTERVAL,
            monotonic_clock=monotonic_clock,
            wall_clock=wall_clock,
            search_start_writer=search_start_store,
            search_start_reader=search_start_store,
            transport_factory=httpx.AsyncHTTPTransport,
        )

    def _webui_thread(
        self,
        *,
        config: LoadedConfig,
        status_reading_store: InMemoryStatusReadingStore,
        node_metric_store: InMemoryNodeMetricStore,
        open_alert_store: InMemoryOpenAlertStore,
        shutdown_requester: RequestShutdown,
        engine: MatchingEngine,
        wall_clock: WallClock,
        monotonic_clock: MonotonicClock,
        database_opener: SqliteDatabaseOpener,
    ) -> UvicornServerThread:
        """The read-only webui on its OWN thread + loop (spec §5), not started yet. It shares with
        the crawler the parsed config (immutable), the engine and the clocks (no state after their
        construction), the status reading, node metric and open alert stores (whole snapshots
        swapped, never mutated) and the run state (every change scheduled on the crawler's loop).
        It reads through its OWN ``ThreadReadConnections``, one connection per thread, each opened
        by ``database_opener``."""
        crawler_config = config.crawler_config
        webui_package_directory = Path(p2pwatch.adapters.driving.webui.__file__).parent
        local_db_path = Path(crawler_config.local_db_path)
        catalog_db_path = Path(crawler_config.catalog_db_path)
        local_read_connections = ThreadReadConnections(
            local_db_path, open_reader=database_opener.open_reader
        )
        node_state_reader = SqliteNodeStateReader(local_read_connections)
        catalog_read_connections = ThreadReadConnections(
            catalog_db_path, open_reader=database_opener.open_reader
        )
        catalog_file_reader = SqliteCatalogFileReader(catalog_read_connections)
        source_reader = SqliteSourceReader(catalog_read_connections)
        app = build_webui_app(
            target_segments=config.targets,
            templates_directory=webui_package_directory / "templates",
            static_directory=webui_package_directory / "static",
            shutdown_requester=shutdown_requester,
            crawl_summarizer=SummarizeCrawl(
                target_ids=tuple(target.target_id for target in config.targets),
                coverage_reader=SqliteCoverageReader(catalog_read_connections),
                node_state_reader=node_state_reader,
                status_reading_reader=status_reading_store,
                monotonic_clock=monotonic_clock,
                status_interval=crawler_config.health.client_status_interval,
            ),
            node_describer=DescribeNode(
                node_state_reader=node_state_reader, open_alert_reader=open_alert_store
            ),
            file_lister=ListFiles(catalog_file_reader),
            file_describer=DescribeFile(
                catalog_file_reader=catalog_file_reader,
                source_reader=source_reader,
                explainer=MatchingExplainer(engine=engine),
                wall_clock=wall_clock,
                source_period_gap=crawler_config.webui.source_period_gap,
            ),
            source_lister=ListSources(source_reader),
            source_describer=DescribeSource(
                source_reader=source_reader,
                wall_clock=wall_clock,
                source_period_gap=crawler_config.webui.source_period_gap,
            ),
            source_name_describer=DescribeSourceName(
                source_reader=source_reader,
                wall_clock=wall_clock,
                source_period_gap=crawler_config.webui.source_period_gap,
            ),
            console_query_runner=RunConsoleQuery(
                {
                    ConsoleDatabase.CATALOG: SqliteSqlExecutor(
                        catalog_db_path,
                        open_reader=database_opener.open_reader,
                        monotonic_clock=monotonic_clock,
                        budget_check_instructions=_CONSOLE_BUDGET_CHECK_INSTRUCTIONS,
                    ),
                    ConsoleDatabase.LOCAL: SqliteSqlExecutor(
                        local_db_path,
                        open_reader=database_opener.open_reader,
                        monotonic_clock=monotonic_clock,
                        budget_check_instructions=_CONSOLE_BUDGET_CHECK_INSTRUCTIONS,
                    ),
                }
            ),
            node_metric_lister=ListNodeMetrics(node_metric_store),
            health_describer=DescribeHealth(open_alert_store),
            amule_url=crawler_config.webui.amule_url,
        )
        return UvicornServerThread(
            app,
            address=self._webui_address,
            start_timeout_seconds=_WEBUI_START_TIMEOUT_SECONDS,
            join_timeout_seconds=_WEBUI_JOIN_TIMEOUT_SECONDS,
            serving_resources=(catalog_read_connections, local_read_connections),
        )

    async def run_crawler(
        self, *, config_path: PurePath, targets_path: PurePath, matcher_path: PurePath
    ) -> None:
        """Opens the resources in one ``async with``, runs ``CrawlerLifecycle`` in it to shutdown,
        then closes them in the reverse order (§6).

        Only the shutdown is bounded: an overrun raises ``ShutdownDeadlineError`` once all is
        closed, and a close still holding the process ``CLOSE_TIMEOUT_SECONDS`` later exits it.
        """
        config = load_config(
            Path(config_path),
            targets_path=Path(targets_path),
            matcher_path=Path(matcher_path),
            env=self._env,
        )
        crawler_config = config.crawler_config
        self._root_logger.setLevel(crawler_config.observability.log_level)
        # Startup version line (spec 2026-07-10-git-driven-versioning): the number baked into the
        # installed wheel by the build (setuptools-scm / SETUPTOOLS_SCM_PRETEND_VERSION), so an
        # operator can correlate a running node to a release.
        _logger.info("p2pwatch version %s", version("p2pwatch"))
        wall_clock = SystemWallClock()
        monotonic_clock = AsyncioMonotonicClock()
        waker = AsyncioWaker()
        # On the crawler's OWN loop, so the webui thread changes it thread-safely.
        run_state_store = AsyncioRunStateStore(loop=asyncio.get_running_loop())
        shutdown_requester = RequestShutdown(run_state_store)
        process = PosixProcess(shutdown_requester)
        # The one owner of faulthandler's one timer: the frozen loop's exit, then the last resort.
        exit_timer = FaulthandlerExitTimer(
            dump_traceback_later=faulthandler.dump_traceback_later,
            cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
            timeout=_LOOP_WATCHDOG_TIMEOUT,
            beat=_LOOP_WATCHDOG_BEAT,
        )
        opener = _database_opener(
            is_shutdown_requested=process.is_signalled,
            wall_clock=wall_clock,
            monotonic_clock=monotonic_clock,
        )
        engine = MatchingEngine(
            config.matcher_config,
            targets=config.targets,
            max_filename_length=_MAX_FILENAME_LENGTH,
        )
        status_reading_store = InMemoryStatusReadingStore((_AMULE_CLIENT_NAME,))
        node_metric_store = InMemoryNodeMetricStore()
        open_alert_store = InMemoryOpenAlertStore()

        def build_webui_thread() -> UvicornServerThread:
            return self._webui_thread(
                config=config,
                status_reading_store=status_reading_store,
                node_metric_store=node_metric_store,
                open_alert_store=open_alert_store,
                shutdown_requester=shutdown_requester,
                engine=engine,
                wall_clock=wall_clock,
                monotonic_clock=monotonic_clock,
                database_opener=opener,
            )

        try:
            # Opened in this order, closed in the reverse: the signal handlers go last.
            async with (
                process,
                # Entered disarmed, the steady state unbounded: the run arms it at the shutdown.
                shutdown_bound(
                    deadline_seconds=crawler_config.shutdown_deadline_seconds,
                    close_margin_seconds=CLOSE_TIMEOUT_SECONDS,
                    exit_timer=exit_timer,
                ) as arm_shutdown_bound,
                _closing(opener.open_catalog(Path(crawler_config.catalog_db_path))) as catalog,
                _closing(opener.open_local(Path(crawler_config.local_db_path))) as local,
                serve_webui(build_webui_thread) as webui,
                # Tolerates amuled down and a refused password.
                self._amule_api_client(
                    crawler_config,
                    monotonic_clock=monotonic_clock,
                    wall_clock=wall_clock,
                    search_start_store=SqliteSearchStartStore(local),
                ) as amule_client,
            ):
                node_id_store = SqliteNodeIdStore(local)
                # Read from local.db, or written there at the node's first start.
                node_id = NodeIdResolver(
                    node_id_reader=node_id_store,
                    node_id_writer=node_id_store,
                    node_id_generator=Uuid4NodeIdGenerator(),
                    wall_clock=wall_clock,
                ).resolve()
                observability = _observability(
                    node_id,
                    crawler_config=crawler_config,
                    node_metric_store=node_metric_store,
                    open_alert_store=open_alert_store,
                    status_reading_store=status_reading_store,
                    waker=waker,
                    wall_clock=wall_clock,
                )
                observation_store = SqliteObservationStore(catalog)
                decision_store = SqliteDecisionStore(catalog)
                backoff_state_store = SqliteBackoffStateStore(local)
                backoff = BackoffRegistry(
                    _backoff_policy(crawler_config),
                    wall_clock=wall_clock,
                    monotonic_clock=monotonic_clock,
                    jitter_generator=RandomJitterGenerator(
                        jitter_seed=None
                    ),  # seeded by the system's entropy
                    backoff_state_reader=backoff_state_store,
                )
                file_judge = FileJudge(
                    observation_reader=observation_store,
                    decision_writer=decision_store,
                    decision_reader=decision_store,
                    engine=engine,
                    waker=waker,
                    dispatch=observability.dispatch,
                    wall_clock=wall_clock,
                    node_id=node_id,
                )
                webui_watch = WebuiThreadWatch(
                    thread_alive=webui.is_alive,
                    relaunch=webui.relaunch,
                    monotonic_clock=monotonic_clock,
                )
                # A relaunch: the latest thread's join, then a new one's start.
                relaunch_bound = timedelta(
                    seconds=_WEBUI_JOIN_TIMEOUT_SECONDS + _WEBUI_START_TIMEOUT_SECONDS
                )
                works = self._supervised_works(
                    SupervisedWork(work=webui_watch, time_limit=relaunch_bound + TIME_LIMIT_MARGIN),
                    amule_client=amule_client,
                    config=config,
                    catalog=catalog,
                    local=local,
                    observation_store=observation_store,
                    decision_store=decision_store,
                    backoff_state_store=backoff_state_store,
                    backoff=backoff,
                    file_judge=file_judge,
                    observability=observability,
                    waker=waker,
                    wall_clock=wall_clock,
                    monotonic_clock=monotonic_clock,
                )
                lifecycle = _lifecycle(
                    works,
                    backoff=backoff,
                    file_judge=file_judge,
                    crawler_config=crawler_config,
                    catalog=catalog,
                    observability=observability,
                    run_state_store=run_state_store,
                    monotonic_clock=monotonic_clock,
                    exit_timer=exit_timer,
                )
                await lifecycle.run(arm_shutdown_bound=arm_shutdown_bound)
                _print_progress("Workers stopped.")
                _print_progress("amuled session closing…")
        except OpeningInterruptedError as interruption:
            _print_progress(f"Shutdown requested during the start: {interruption}; exiting.")
        else:
            _print_progress("Databases closed: exiting.")

    def _supervised_works(
        self,
        webui_watch: SupervisedWork,
        *,
        amule_client: AmuleApiClient,
        config: LoadedConfig,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        observation_store: SqliteObservationStore,
        decision_store: SqliteDecisionStore,
        backoff_state_store: SqliteBackoffStateStore,
        backoff: BackoffRegistry,
        file_judge: FileJudge,
        observability: _Observability,
        waker: Waker,
        wall_clock: WallClock,
        monotonic_clock: MonotonicClock,
    ) -> Sequence[SupervisedWork]:
        """``webui_watch``, then the works over ``amule_client``, then a work per notification
        service."""
        crawler_config = config.crawler_config
        # Download enabled ⟺ the ``download`` section is present (``enabled: true``).
        download_config = crawler_config.download
        cataloguer = Cataloguer(
            observation_writer=observation_store,
            file_judge=file_judge,
            dispatch=observability.dispatch,
            wall_clock=wall_clock,
            node_id=observability.node_id,
            logger=StdlibLogger(Cataloguer.__module__),
        )
        client_works = supervised_works(
            amule_client=amule_client,
            client_name=_AMULE_CLIENT_NAME,
            channels=CHANNELS,
            keywords=crawler_config.search.keywords,
            download_steps=(
                None
                if download_config is None
                else DownloadSteps(
                    download_config,
                    client_name=_AMULE_CLIENT_NAME,
                    targets=config.targets,
                    local_connection=local,
                    catalog_connection=catalog,
                    observation_store=observation_store,
                    decision_store=decision_store,
                    waker=waker,
                    wall_clock=wall_clock,
                    monotonic_clock=monotonic_clock,
                    dispatch=observability.dispatch,
                    node_health=observability.node_health,
                    node_id=observability.node_id,
                )
            ),
            backoff=backoff,
            backoff_saver=BackoffSaver(
                backoff=backoff,
                backoff_state_writer=backoff_state_store,
                logger=StdlibLogger(BackoffSaver.__module__),
            ),
            cataloguer=cataloguer,
            status_reading_writer=observability.status_reading_store,
            node_health=observability.node_health,
            dispatch=observability.dispatch,
            wall_clock=wall_clock,
            monotonic_clock=monotonic_clock,
            time_limits=AmuleWorkTimeLimits(
                request_bound=timedelta(seconds=_AMULE_API_REQUEST_BOUND_SECONDS),
                search_budget=timedelta(seconds=SEARCH_BUDGET_SECONDS),
                keywords=[Keyword(keyword) for keyword in crawler_config.search.keywords],
            ),
            health=crawler_config.health,
            node_id=observability.node_id,
        )
        timeout_seconds = crawler_config.observability.notification_timeout_seconds
        works = [
            webui_watch,
            *client_works,
            *notification_sending(
                _notification_senders(
                    observability, notifier=observability.notifier, timeout_seconds=timeout_seconds
                ),
                notification_timeout_seconds=timeout_seconds,
            ),
        ]
        for supervised in works:
            seconds = supervised.time_limit.total_seconds()
            _logger.debug("%s: time limit %g s", supervised.work, seconds)
        return works


def _database_opener(
    *, is_shutdown_requested: ShutdownCheck, wall_clock: WallClock, monotonic_clock: MonotonicClock
) -> SqliteDatabaseOpener:
    """The opener of both databases, which copies and migrates them, a shutdown requested meanwhile
    raising ``OpeningInterruptedError``, and of the webui's read connections."""
    ticker = ThreadingTicker(monotonic_clock)
    return SqliteDatabaseOpener(
        SqlitePreMigrationCopier(
            wall_clock,
            ticker=ticker,
            free_bytes=lambda directory: ShutilFreeSpaceMeter(directory).free_bytes(),
        ),
        ticker=ticker,
        free_bytes=lambda directory: ShutilFreeSpaceMeter(directory).free_bytes(),
        # None: the process's own symbols, the C library's included.
        memory_releaser=GlibcMemoryReleaser(ctypes.CDLL(None)),
        is_shutdown_requested=is_shutdown_requested,
    )


def _observability(
    node_id: NodeId,
    *,
    crawler_config: CrawlerConfig,
    node_metric_store: InMemoryNodeMetricStore,
    open_alert_store: InMemoryOpenAlertStore,
    status_reading_store: InMemoryStatusReadingStore,
    waker: Waker,
    wall_clock: WallClock,
) -> _Observability:
    """What tells how the node ``node_id`` runs, through the stores the webui reads in memory."""
    notifier = _notifier(crawler_config.observability)
    service_parts = notification_service_dependencies(notifier.services(), node_id=node_id)
    outbox = NotificationOutbox(waker=waker)
    dispatch = ObservabilityDispatcher(
        logger=StdlibLogger(ObservabilityDispatcher.__module__),
        node_metric_writer=node_metric_store,
        leave_notification=outbox.leave,
        services=tuple(service_parts),
    ).dispatch
    node_health = NodeHealth(
        logger=StdlibLogger(NodeHealth.__module__),
        dispatch=dispatch,
        open_alert_writer=open_alert_store,
        wall_clock=wall_clock,
    )
    return _Observability(
        node_id=node_id,
        dispatch=dispatch,
        node_health=node_health,
        outbox=outbox,
        notifier=notifier,
        service_parts=service_parts,
        node_metric_store=node_metric_store,
        open_alert_store=open_alert_store,
        status_reading_store=status_reading_store,
    )


def _notifier(observability_config: ObservabilityConfig) -> AppriseNotifier:
    """A notifier sending to each service ``crawler.yml`` lists, such as a Discord webhook."""
    return AppriseNotifier(
        tuple((t.url, t.audience, t.node_prefix) for t in observability_config.notifications),
        apprise_factory=apprise.Apprise,
    )


def _notification_senders(
    observability: _Observability, *, notifier: AppriseNotifier, timeout_seconds: float
) -> list[NotificationSender]:
    """One per service, sending the outbox's notifications left for it through ``notifier``."""
    return [
        NotificationSender(
            service=service,
            outbox=observability.outbox,
            notifier=notifier,
            notification_timeout_seconds=timeout_seconds,
            node_health=observability.node_health,
            service_dependencies=observability.service_parts,
            logger=StdlibLogger(NotificationSender.__module__),
        )
        for service in observability.service_parts
    ]


def _lifecycle(
    works: Sequence[SupervisedWork],
    *,
    backoff: BackoffRegistry,
    file_judge: FileJudge,
    crawler_config: CrawlerConfig,
    catalog: sqlite3.Connection,
    observability: _Observability,
    run_state_store: AsyncioRunStateStore,
    monotonic_clock: MonotonicClock,
    exit_timer: FaulthandlerExitTimer,
) -> CrawlerLifecycle:
    """The crawler from its start to its stop, ``backoff``'s waits resumed, the catalog judged again
    by ``file_judge``, the supervisor running ``works``, its last sends through a notifier of its
    own."""
    supervisor = Supervisor(
        works=works,
        run_state_reader=run_state_store,
        monotonic_clock=monotonic_clock,
        node_health=observability.node_health,
        node_id=observability.node_id,
        logger=StdlibLogger(Supervisor.__module__),
    )
    return CrawlerLifecycle(
        node_id=observability.node_id,
        dispatch=observability.dispatch,
        catalog_reevaluator=CatalogReevaluator(
            file_judge=file_judge,
            catalog_scan_reader=SqliteCatalogScanReader(catalog),
            progress_every_files=_REEVALUATION_PROGRESS_EVERY_FILES,
            run_state_reader=run_state_store,
            monotonic_clock=monotonic_clock,
            dispatch=observability.dispatch,
            node_id=observability.node_id,
            logger=StdlibLogger(CatalogReevaluator.__module__),
        ),
        backoff=backoff,
        download_enabled=crawler_config.download is not None,
        supervisor=supervisor,
        # A notifier of its own, for the sends left once every work has stopped.
        notification_senders=_notification_senders(
            observability,
            notifier=_notifier(crawler_config.observability),
            timeout_seconds=crawler_config.observability.notification_timeout_seconds,
        ),
        # Armed by the run alone, so after the copy and the migrations, which hold the loop.
        loop_watchdog=exit_timer,
        logger=StdlibLogger(CrawlerLifecycle.__module__),
    )
