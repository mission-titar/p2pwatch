"""``ReadingComposer``: what lives as long as a reading thread of the webui, the readers on its two
connections and the app they serve, each piece built once, at its first read."""

import sqlite3
from pathlib import Path

from starlette.applications import Starlette

import p2pwatch.adapters.driving.webui
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_file_reader import (
    SqliteCatalogFileReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_coverage_reader import SqliteCoverageReader
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_state_reader import (
    SqliteNodeStateReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_reader import SqliteSourceReader
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_sql_executor import SqliteSqlExecutor
from p2pwatch.adapters.driving.webui.app import build_app as build_webui_app
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.node_metric_reader import NodeMetricReader
from p2pwatch.application.ports.driven.open_alert_reader import OpenAlertReader
from p2pwatch.application.ports.driven.status_reading_reader import StatusReadingReader
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.services.describe_file_service import DescribeFileService
from p2pwatch.application.services.describe_health_service import DescribeHealthService
from p2pwatch.application.services.describe_node_service import DescribeNodeService
from p2pwatch.application.services.describe_source_name_service import DescribeSourceNameService
from p2pwatch.application.services.describe_source_service import DescribeSourceService
from p2pwatch.application.services.list_files_service import ListFilesService
from p2pwatch.application.services.list_node_metrics_service import ListNodeMetricsService
from p2pwatch.application.services.list_sources_service import ListSourcesService
from p2pwatch.application.services.request_shutdown_service import RequestShutdownService
from p2pwatch.application.services.run_console_query_service import RunConsoleQueryService
from p2pwatch.application.services.summarize_crawl_service import SummarizeCrawlService
from p2pwatch.composition.locked_cached_property import LockedCachedProperty
from p2pwatch.domain.console_query import ConsoleDatabase
from p2pwatch.domain.crawler_config import LoadedConfig
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.matching_read import MatchingExplainer

# How many SQLite VM steps the SQL console runs between two checks of its query budget.
_CONSOLE_BUDGET_CHECK_INSTRUCTIONS = 1000


class ReadingComposer:
    """Builds the webui's app on a reading thread's connections to both databases, from the
    process's pieces: the readers, the pages' reads and the console."""

    def __init__(
        self,
        config: LoadedConfig,
        *,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        connector: SqliteDatabaseConnector,
        engine: MatchingEngine,
        wall_clock: WallClock,
        monotonic_clock: MonotonicClock,
        status_reading_reader: StatusReadingReader,
        node_metric_reader: NodeMetricReader,
        open_alert_reader: OpenAlertReader,
        request_shutdown_service: RequestShutdownService,
    ) -> None:
        self._config = config
        self._crawler_config = config.crawler_config
        self._catalog = catalog
        self._local = local
        self._connector = connector
        self._engine = engine
        self._wall_clock = wall_clock
        self._monotonic_clock = monotonic_clock
        self._status_reading_reader = status_reading_reader
        self._node_metric_reader = node_metric_reader
        self._open_alert_reader = open_alert_reader
        self._request_shutdown_service = request_shutdown_service

    @LockedCachedProperty
    def catalog_file_reader(self) -> SqliteCatalogFileReader:
        return SqliteCatalogFileReader(self._catalog)

    @LockedCachedProperty
    def source_reader(self) -> SqliteSourceReader:
        return SqliteSourceReader(self._catalog)

    @LockedCachedProperty
    def coverage_reader(self) -> SqliteCoverageReader:
        return SqliteCoverageReader(self._catalog)

    @LockedCachedProperty
    def node_state_reader(self) -> SqliteNodeStateReader:
        return SqliteNodeStateReader(self._local)

    @LockedCachedProperty
    def reads(self) -> WebuiReads:
        source_period_gap = self._crawler_config.webui.source_period_gap
        return WebuiReads(
            summarize_crawl_use_case=SummarizeCrawlService(
                target_ids=tuple(target.target_id for target in self._config.targets),
                coverage_reader=self.coverage_reader,
                node_state_reader=self.node_state_reader,
                status_reading_reader=self._status_reading_reader,
                monotonic_clock=self._monotonic_clock,
                status_interval=self._crawler_config.health.client_status_interval,
            ),
            describe_node_use_case=DescribeNodeService(
                node_state_reader=self.node_state_reader, open_alert_reader=self._open_alert_reader
            ),
            list_files_use_case=ListFilesService(self.catalog_file_reader),
            describe_file_use_case=DescribeFileService(
                catalog_file_reader=self.catalog_file_reader,
                source_reader=self.source_reader,
                explainer=MatchingExplainer(engine=self._engine),
                wall_clock=self._wall_clock,
                source_period_gap=source_period_gap,
            ),
            list_sources_use_case=ListSourcesService(self.source_reader),
            describe_source_use_case=DescribeSourceService(
                source_reader=self.source_reader,
                wall_clock=self._wall_clock,
                source_period_gap=source_period_gap,
            ),
            describe_source_name_use_case=DescribeSourceNameService(
                source_reader=self.source_reader,
                wall_clock=self._wall_clock,
                source_period_gap=source_period_gap,
            ),
        )

    @LockedCachedProperty
    def run_console_query_service(self) -> RunConsoleQueryService:
        """A connection of its own per query, to the database the operator chooses."""
        return RunConsoleQueryService(
            {
                database: SqliteSqlExecutor(
                    Path(path),
                    reader_connector=self._connector.reader,
                    monotonic_clock=self._monotonic_clock,
                    budget_check_instructions=_CONSOLE_BUDGET_CHECK_INSTRUCTIONS,
                )
                for database, path in (
                    (ConsoleDatabase.CATALOG, self._crawler_config.catalog_db_path),
                    (ConsoleDatabase.LOCAL, self._crawler_config.local_db_path),
                )
            }
        )

    @LockedCachedProperty
    def app(self) -> Starlette:
        webui_package_directory = Path(p2pwatch.adapters.driving.webui.__file__).parent
        return build_webui_app(
            target_segments=self._config.targets,
            templates_directory=webui_package_directory / "templates",
            static_directory=webui_package_directory / "static",
            request_shutdown_use_case=self._request_shutdown_service,
            reads=self.reads,
            run_console_query_use_case=self.run_console_query_service,
            list_node_metrics_use_case=ListNodeMetricsService(self._node_metric_reader),
            describe_health_use_case=DescribeHealthService(self._open_alert_reader),
            amule_url=self._crawler_config.webui.amule_url,
        )
