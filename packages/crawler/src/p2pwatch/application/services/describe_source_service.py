"""``DescribeSourceService``: a page of a source's names and its sharing periods over the requested
interval."""

from datetime import datetime, timedelta

from p2pwatch.application.ports.driven.source_reader import SourceReader
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.ports.driving.describe_source_use_case import (
    DescribeSourceUseCase,
    SourceDescription,
)
from p2pwatch.application.services.paging import PAGE_SIZE, page_to_read
from p2pwatch.domain.identifiers import SourceId
from p2pwatch.domain.interval import requested_interval
from p2pwatch.domain.sharing_period import PeriodWindow


class DescribeSourceService(DescribeSourceUseCase):
    def __init__(
        self, *, source_reader: SourceReader, wall_clock: WallClock, source_period_gap: timedelta
    ) -> None:
        self._source_reader = source_reader
        self._wall_clock = wall_clock
        self._source_period_gap = source_period_gap

    def describe_source(
        self,
        source_id: SourceId,
        *,
        page: int,
        requested_since: datetime | None,
        requested_until: datetime | None,
    ) -> SourceDescription | None:
        now = self._wall_clock.now().replace(microsecond=0)
        interval = requested_interval(requested_since, requested_until=requested_until, now=now)
        page_read = page_to_read(page)
        source_history = self._source_reader.read_source_history(
            source_id,
            limit=PAGE_SIZE,
            offset=(page_read - 1) * PAGE_SIZE,
            window=PeriodWindow(
                since=interval.since, until=interval.until, gap=self._source_period_gap
            ),
        )
        if source_history is None:
            return None
        return SourceDescription(
            source_history=source_history,
            page=page_read,
            # A full page offers the next one, even when it turns out empty.
            has_next_page=len(source_history.source_under_names) >= PAGE_SIZE,
            interval=interval,
            now=now,
        )
