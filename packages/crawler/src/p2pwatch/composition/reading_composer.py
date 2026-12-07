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
from p2pwatch.application.ports.driving.shutdown_requester import ShutdownRequester
from p2pwatch.application.use_cases.describe_file import DescribeFile
from p2pwatch.application.use_cases.describe_health import DescribeHealth
from p2pwatch.application.use_cases.describe_node import DescribeNode
from p2pwatch.application.use_cases.describe_source import DescribeSource
from p2pwatch.application.use_cases.describe_source_name import DescribeSourceName
from p2pwatch.application.use_cases.list_files import ListFiles
from p2pwatch.application.use_cases.list_node_metrics import ListNodeMetrics
from p2pwatch.application.use_cases.list_sources import ListSources
from p2pwatch.application.use_cases.run_console_query import RunConsoleQuery
from p2pwatch.application.use_cases.summarize_crawl import SummarizeCrawl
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
        shutdown_requester: ShutdownRequester,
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
        self._shutdown_requester = shutdown_requester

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
            crawl_summarizer=SummarizeCrawl(
                target_ids=tuple(target.target_id for target in self._config.targets),
                coverage_reader=self.coverage_reader,
                node_state_reader=self.node_state_reader,
                status_reading_reader=self._status_reading_reader,
                monotonic_clock=self._monotonic_clock,
                status_interval=self._crawler_config.health.client_status_interval,
            ),
            node_describer=DescribeNode(
                node_state_reader=self.node_state_reader, open_alert_reader=self._open_alert_reader
            ),
            file_lister=ListFiles(self.catalog_file_reader),
            file_describer=DescribeFile(
                catalog_file_reader=self.catalog_file_reader,
                source_reader=self.source_reader,
                explainer=MatchingExplainer(engine=self._engine),
                wall_clock=self._wall_clock,
                source_period_gap=source_period_gap,
            ),
            source_lister=ListSources(self.source_reader),
            source_describer=DescribeSource(
                source_reader=self.source_reader,
                wall_clock=self._wall_clock,
                source_period_gap=source_period_gap,
            ),
            source_name_describer=DescribeSourceName(
                source_reader=self.source_reader,
                wall_clock=self._wall_clock,
                source_period_gap=source_period_gap,
            ),
        )

    @LockedCachedProperty
    def console_query_runner(self) -> RunConsoleQuery:
        """A connection of its own per query, to the database the operator chooses."""
        return RunConsoleQuery(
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
            shutdown_requester=self._shutdown_requester,
            reads=self.reads,
            console_query_runner=self.console_query_runner,
            node_metric_lister=ListNodeMetrics(self._node_metric_reader),
            health_describer=DescribeHealth(self._open_alert_reader),
            amule_url=self._crawler_config.webui.amule_url,
        )
