"""``ProcessComposer``: what lives as long as the process, every adapter a test replaces by a double
among them, each piece built once, at its first read."""

import ctypes
import faulthandler
import os
import sqlite3
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager, contextmanager
from datetime import timedelta
from pathlib import Path

import apprise
import httpx
from starlette.applications import Starlette

import p2pwatch.adapters.driving.webui
from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.asyncio_download_action_store import AsyncioDownloadActionStore
from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.asyncio_waker import AsyncioWaker
from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from p2pwatch.adapters.driven.glibc_memory_releaser import GlibcMemoryReleaser
from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.observability.apprise_notifier import AppriseNotifier
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_id_store import SqliteNodeIdStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    SqlitePreMigrationCopier,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_search_start_store import (
    SqliteSearchStartStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_sql_executor import SqliteSqlExecutor
from p2pwatch.adapters.driven.random_jitter_generator import RandomJitterGenerator
from p2pwatch.adapters.driven.shutil_free_space_meter import ShutilFreeSpaceMeter
from p2pwatch.adapters.driven.system_wall_clock import SystemWallClock
from p2pwatch.adapters.driven.threading_ticker import ThreadingTicker
from p2pwatch.adapters.driven.uuid4_node_id_generator import Uuid4NodeIdGenerator
from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import AppScope
from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_webui_thread import (
    UvicornWebuiThread,
    serving_webui,
)
from p2pwatch.adapters.driving.process.posix_process import PosixProcess
from p2pwatch.adapters.driving.webui.app import build_app as build_webui_app
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.adapters.driving.webui.webui_reads_scope import WebuiReadsScope
from p2pwatch.application.ports.driven.jitter_generator import JitterGenerator
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.ports.driven.webui_thread import WebuiThread
from p2pwatch.application.services.abandon_download_service import AbandonDownloadService
from p2pwatch.application.services.describe_health_service import DescribeHealthService
from p2pwatch.application.services.list_node_metrics_service import ListNodeMetricsService
from p2pwatch.application.services.request_shutdown_service import RequestShutdownService
from p2pwatch.application.services.resume_download_service import ResumeDownloadService
from p2pwatch.application.services.retry_download_service import RetryDownloadService
from p2pwatch.application.services.run_console_query_service import RunConsoleQueryService
from p2pwatch.application.steps.node_id_resolver import NodeIdResolver
from p2pwatch.composition.crawl_composer import (
    WEBUI_JOIN_TIMEOUT_SECONDS,
    WEBUI_START_TIMEOUT_SECONDS,
    CrawlComposer,
)
from p2pwatch.composition.job_time_limits import TIME_LIMIT_MARGIN
from p2pwatch.composition.locked_cached_property import LockedCachedProperty
from p2pwatch.composition.reading_composer import ReadingComposer
from p2pwatch.domain.console_query import ConsoleDatabase
from p2pwatch.domain.crawler_config import LoadedConfig
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine

# The label of the one client a node drives: crawler.yml has no key to name it.
_AMULE_CLIENT_NAME = ClientName("amuled")
# httpx bounds each phase alone, so a server trickling its answer would hold a request for ever.
_AMULE_API_REQUEST_BOUND_SECONDS = 60.0
# Rows asked for per list request. Every list route caps at 100 when `limit` is omitted, which
# would silently truncate the shared-file sweep completion detection depends on (§7.5).
_AMULE_API_PAGE_SIZE = 500
# How often a search's progress is read: local traffic with our own daemon.
_AMULE_API_PROGRESS_POLL_INTERVAL = timedelta(seconds=5)
# A longer filename is never matched: it bounds the matching's cost on what a peer advertises.
_MAX_FILENAME_LENGTH = 4096
# The last resort's margin past the shutdown deadline: Docker's 30 s grace leaves 5 s past the
# longest deadline.
LAST_RESORT_MARGIN_SECONDS = 5.0
# The time limits' margin, past which an iteration is cut anyway: 30 beats of 10 s before it fires.
_LOOP_WATCHDOG_TIMEOUT = TIME_LIMIT_MARGIN
_LOOP_WATCHDOG_BEAT = timedelta(seconds=10)
# How many SQLite VM steps the SQL console runs between two checks of its query budget.
_CONSOLE_BUDGET_CHECK_INSTRUCTIONS = 1000


class ProcessComposer(AppScope, WebuiReadsScope):
    """Builds what the node keeps from its start to its exit, from its config files: its clocks,
    its databases' connector, its webui's threads and app, its client."""

    def __init__(
        self,
        config: LoadedConfig,
        *,
        webui_address: tuple[str, int],
        amule_api_address: tuple[str, int],
        amule_api_timeout_seconds: float,
    ) -> None:
        self._config = config
        self._crawler_config = config.crawler_config
        self._webui_address = webui_address
        self._amule_api_address = amule_api_address
        self._amule_api_timeout_seconds = amule_api_timeout_seconds

    @LockedCachedProperty
    def wall_clock(self) -> WallClock:
        return SystemWallClock()

    @LockedCachedProperty
    def monotonic_clock(self) -> MonotonicClock:
        return AsyncioMonotonicClock()

    @LockedCachedProperty
    def waker(self) -> Waker:
        return AsyncioWaker()

    @LockedCachedProperty
    def jitter_generator(self) -> JitterGenerator:
        return RandomJitterGenerator(jitter_seed=None)  # seeded by the system's entropy

    @LockedCachedProperty
    def exit_timer(self) -> FaulthandlerExitTimer:
        """The one owner of faulthandler's one timer: the frozen loop's exit, then the last
        resort."""
        return FaulthandlerExitTimer(
            dump_traceback_later=faulthandler.dump_traceback_later,
            cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
            monotonic_clock=self.monotonic_clock,
            timeout=_LOOP_WATCHDOG_TIMEOUT,
            beat=_LOOP_WATCHDOG_BEAT,
        )

    @LockedCachedProperty
    def last_resort_delay(self) -> timedelta:
        deadline_seconds = self._crawler_config.shutdown_deadline_seconds
        return timedelta(seconds=deadline_seconds + LAST_RESORT_MARGIN_SECONDS)

    @LockedCachedProperty
    def shutdown_request_store(self) -> AsyncioShutdownRequestStore:
        return AsyncioShutdownRequestStore()

    @LockedCachedProperty
    def request_shutdown_service(self) -> RequestShutdownService:
        return RequestShutdownService(
            self.shutdown_request_store,
            last_resort_exit=self.exit_timer,
            last_resort_delay=self.last_resort_delay,
        )

    @LockedCachedProperty
    def download_action_store(self) -> AsyncioDownloadActionStore:
        """The operator's actions on a download, which the webui records and the crawl takes."""
        return AsyncioDownloadActionStore()

    @LockedCachedProperty
    def posix_process(self) -> PosixProcess:
        return PosixProcess(self.request_shutdown_service)

    @LockedCachedProperty
    def connector(self) -> SqliteDatabaseConnector:
        """The connector of both databases, which copies and migrates them, a shutdown requested
        meanwhile raising ``OpeningInterruptedError``, and of the webui's read connections."""
        ticker = ThreadingTicker(self.monotonic_clock)
        return SqliteDatabaseConnector(
            SqlitePreMigrationCopier(
                self.wall_clock,
                ticker=ticker,
                free_space_meter=ShutilFreeSpaceMeter(),
                link=os.link,
            ),
            ticker=ticker,
            free_space_meter=ShutilFreeSpaceMeter(),
            # None: the process's own symbols, the C library's included.
            memory_releaser=GlibcMemoryReleaser(ctypes.CDLL(None)),
            shutdown_request_reader=self.shutdown_request_store,
        )

    @LockedCachedProperty
    def engine(self) -> MatchingEngine:
        return MatchingEngine(
            self._config.matcher_config,
            targets=self._config.targets,
            max_filename_length=_MAX_FILENAME_LENGTH,
        )

    @LockedCachedProperty
    def status_reading_store(self) -> InMemoryStatusReadingStore:
        return InMemoryStatusReadingStore((_AMULE_CLIENT_NAME,))

    @LockedCachedProperty
    def node_metric_store(self) -> InMemoryNodeMetricStore:
        return InMemoryNodeMetricStore()

    @LockedCachedProperty
    def open_alert_store(self) -> InMemoryOpenAlertStore:
        return InMemoryOpenAlertStore()

    def notifier(self) -> AppriseNotifier:
        """A notifier of its own, sending to each destination crawler.yml lists, such as a Discord
        webhook."""
        return AppriseNotifier(
            tuple(
                (
                    destination_config.url,
                    destination_config.audience,
                    destination_config.node_prefix,
                )
                for destination_config in self._crawler_config.observability.notifications
            ),
            apprise_factory=apprise.Apprise,
        )

    def amule_client(self, local: sqlite3.Connection) -> AmuleApiClient:
        """The node's one session on amuled, spacing its first searches from the latest starts
        ``local`` kept, the previous run's included."""
        host, port = self._amule_api_address
        search_start_store = SqliteSearchStartStore(local)
        return AmuleApiClient(
            host,
            client_name=_AMULE_CLIENT_NAME,
            port=port,
            password=self._crawler_config.amule_api_password,
            timeout_seconds=self._amule_api_timeout_seconds,
            request_bound_seconds=_AMULE_API_REQUEST_BOUND_SECONDS,
            page_size=_AMULE_API_PAGE_SIZE,
            progress_poll_interval=_AMULE_API_PROGRESS_POLL_INTERVAL,
            monotonic_clock=self.monotonic_clock,
            wall_clock=self.wall_clock,
            search_start_writer=search_start_store,
            search_start_reader=search_start_store,
            transport_factory=httpx.AsyncHTTPTransport,
        )

    def resolve_node_id(self, local: sqlite3.Connection) -> NodeId:
        """The node's id, read from ``local``, or written there at the node's first start."""
        node_id_store = SqliteNodeIdStore(local)
        return NodeIdResolver(
            node_id_reader=node_id_store,
            node_id_writer=node_id_store,
            node_id_generator=Uuid4NodeIdGenerator(),
            wall_clock=self.wall_clock,
        ).resolve()

    @LockedCachedProperty
    def run_console_query_service(self) -> RunConsoleQueryService:
        """A connection of its own per query, to the database the operator chooses."""
        return RunConsoleQueryService(
            {
                database: SqliteSqlExecutor(
                    Path(path),
                    connector=self.connector,
                    monotonic_clock=self.monotonic_clock,
                    budget_check_instructions=_CONSOLE_BUDGET_CHECK_INSTRUCTIONS,
                )
                for database, path in (
                    (ConsoleDatabase.CATALOG, self._crawler_config.catalog_db_path),
                    (ConsoleDatabase.LOCAL, self._crawler_config.local_db_path),
                )
            }
        )

    @contextmanager
    def open_app(self) -> Iterator[Starlette]:
        """The webui's app, opening no connection: each page opens its own through
        ``open_reads``."""
        webui_package_directory = Path(p2pwatch.adapters.driving.webui.__file__).parent
        yield build_webui_app(
            target_segments=self._config.targets,
            templates_directory=webui_package_directory / "templates",
            static_directory=webui_package_directory / "static",
            request_shutdown_use_case=self.request_shutdown_service,
            retry_download_use_case=RetryDownloadService(self.download_action_store),
            abandon_download_use_case=AbandonDownloadService(self.download_action_store),
            resume_download_use_case=ResumeDownloadService(self.download_action_store),
            reads_scope=self,
            run_console_query_use_case=self.run_console_query_service,
            list_node_metrics_use_case=ListNodeMetricsService(self.node_metric_store),
            describe_health_use_case=DescribeHealthService(self.open_alert_store),
            amule_url=self._crawler_config.webui.amule_url,
        )

    @contextmanager
    def open_reads(self) -> Iterator[WebuiReads]:
        """A page's reads on two read connections the entering thread opens, which alone may use
        them, both closed at the exit."""
        crawler_config = self._crawler_config
        with (
            self.connector.reader(Path(crawler_config.catalog_db_path)) as catalog,
            self.connector.reader(Path(crawler_config.local_db_path)) as local,
        ):
            yield ReadingComposer(
                self._config,
                catalog=catalog,
                local=local,
                engine=self.engine,
                wall_clock=self.wall_clock,
                monotonic_clock=self.monotonic_clock,
                status_reading_reader=self.status_reading_store,
                open_alert_reader=self.open_alert_store,
            ).reads

    def webui_thread(self) -> AbstractAsyncContextManager[UvicornWebuiThread]:
        """The read-only webui, served once entered on threads of its own, each serving the app
        ``open_app`` builds."""
        return serving_webui(
            self,
            address=self._webui_address,
            start_timeout_seconds=WEBUI_START_TIMEOUT_SECONDS,
            join_timeout_seconds=WEBUI_JOIN_TIMEOUT_SECONDS,
        )

    def crawl(
        self,
        *,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        amule_client: AmuleApiClient,
        webui_thread: WebuiThread,
        node_id: NodeId,
    ) -> CrawlComposer:
        """The crawl's composer, on the run's resources and this composer's pieces."""
        return CrawlComposer(
            self._config,
            client_name=_AMULE_CLIENT_NAME,
            catalog=catalog,
            local=local,
            amule_client=amule_client,
            webui_thread=webui_thread,
            node_id=node_id,
            wall_clock=self.wall_clock,
            monotonic_clock=self.monotonic_clock,
            waker=self.waker,
            jitter_generator=self.jitter_generator,
            engine=self.engine,
            status_reading_writer=self.status_reading_store,
            node_metric_writer=self.node_metric_store,
            open_alert_writer=self.open_alert_store,
            download_action_reader=self.download_action_store,
            download_action_writer=self.download_action_store,
            shutdown_request_reader=self.shutdown_request_store,
            loop_watchdog=self.exit_timer,
            notifier=self.notifier(),
            # A notifier of its own, for the sends left once every job has stopped.
            last_sends_notifier=self.notifier(),
        )
