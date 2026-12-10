"""Summarizes the crawl from the catalog, local.db and the clients' readings."""

from datetime import timedelta

from p2pwatch.application.ports.driven.coverage_reader import CoverageReader
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.node_state_reader import NodeStateReader
from p2pwatch.application.ports.driven.status_reading_reader import StatusReadingReader
from p2pwatch.application.ports.driving.summarize_crawl_use_case import (
    ClientSummary,
    CrawlSummary,
    SummarizeCrawlUseCase,
)
from p2pwatch.domain.coverage import coverage_of
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.status_reading import is_reading_fresh


class SummarizeCrawlService(SummarizeCrawlUseCase):
    """A reading's age is measured on the monotonic clock, which no wall clock step moves, and
    ``status_interval`` is the clients' (``health.client_status_interval_seconds``)."""

    def __init__(
        self,
        *,
        target_ids: tuple[TargetId, ...],
        coverage_reader: CoverageReader,
        node_state_reader: NodeStateReader,
        status_reading_reader: StatusReadingReader,
        monotonic_clock: MonotonicClock,
        status_interval: timedelta,
    ) -> None:
        self._target_ids = target_ids
        self._status_interval = status_interval
        self._coverage_reader = coverage_reader
        self._node_state_reader = node_state_reader
        self._status_reading_reader = status_reading_reader
        self._monotonic_clock = monotonic_clock

    def summarize_crawl(self) -> CrawlSummary:
        published_readings = self._status_reading_reader.read_readings()
        now = self._monotonic_clock.now()
        tiers_by_target = self._coverage_reader.read_target_coverage()
        return CrawlSummary(
            client_summaries=tuple(
                ClientSummary(
                    client_name=client_name,
                    reading=None if published is None else published.reading,
                    is_fresh=published is not None
                    and is_reading_fresh(
                        now - published.published_at, status_interval=self._status_interval
                    ),
                )
                for client_name, published in published_readings.items()
            ),
            node_state=self._node_state_reader.read_node_state(),
            target_coverages=tuple(
                coverage_of(target_id, tiers=tiers_by_target.get(target_id, ()))
                for target_id in self._target_ids
            ),
        )
