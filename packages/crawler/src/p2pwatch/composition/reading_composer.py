"""``ReadingComposer``: what lives as long as a page's request, the readers on its two connections
and the reads they serve, each piece built once, at its first read."""

import sqlite3

from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_file_reader import (
    SqliteCatalogFileReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_coverage_reader import SqliteCoverageReader
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_state_reader import (
    SqliteNodeStateReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_reader import SqliteSourceReader
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.open_alert_reader import OpenAlertReader
from p2pwatch.application.ports.driven.status_reading_reader import StatusReadingReader
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.services.describe_file_service import DescribeFileService
from p2pwatch.application.services.describe_node_service import DescribeNodeService
from p2pwatch.application.services.describe_source_name_service import DescribeSourceNameService
from p2pwatch.application.services.describe_source_service import DescribeSourceService
from p2pwatch.application.services.list_files_service import ListFilesService
from p2pwatch.application.services.list_sources_service import ListSourcesService
from p2pwatch.application.services.summarize_crawl_service import SummarizeCrawlService
from p2pwatch.composition.locked_cached_property import LockedCachedProperty
from p2pwatch.domain.crawler_config import LoadedConfig
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.matching_read import MatchingExplainer


class ReadingComposer:
    """Builds a page's reads on its request's connections to both databases, from the process's
    pieces: the readers and the use cases on them."""

    def __init__(
        self,
        config: LoadedConfig,
        *,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        engine: MatchingEngine,
        wall_clock: WallClock,
        monotonic_clock: MonotonicClock,
        status_reading_reader: StatusReadingReader,
        open_alert_reader: OpenAlertReader,
    ) -> None:
        self._config = config
        self._crawler_config = config.crawler_config
        self._catalog = catalog
        self._local = local
        self._engine = engine
        self._wall_clock = wall_clock
        self._monotonic_clock = monotonic_clock
        self._status_reading_reader = status_reading_reader
        self._open_alert_reader = open_alert_reader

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
                node_state_reader=self.node_state_reader,
                open_alert_reader=self._open_alert_reader,
                catalog_file_reader=self.catalog_file_reader,
                download_enabled=self._crawler_config.download is not None,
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
