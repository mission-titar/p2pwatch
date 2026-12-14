"""Lists the catalog's sources a page at a time, with the count the sources page shows."""

from p2pwatch.application.ports.driven.source_reader import SourceReader
from p2pwatch.application.ports.driving.list_sources_use_case import (
    ListSourcesUseCase,
    SourceListing,
)
from p2pwatch.application.services.paging import PAGE_SIZE, page_to_read


class ListSourcesService(ListSourcesUseCase):
    def __init__(self, source_reader: SourceReader) -> None:
        self._source_reader = source_reader

    def list_sources(self, *, search_text: str | None, page: int) -> SourceListing:
        page_read = page_to_read(page)
        known_sources = self._source_reader.read_known_sources(
            search_text=search_text, limit=PAGE_SIZE, offset=(page_read - 1) * PAGE_SIZE
        )
        return SourceListing(
            known_sources=known_sources,
            page=page_read,
            # A full page offers the next one, even when it turns out empty.
            has_next_page=len(known_sources) >= PAGE_SIZE,
            source_count=self._source_reader.read_source_count(search_text=search_text),
        )
