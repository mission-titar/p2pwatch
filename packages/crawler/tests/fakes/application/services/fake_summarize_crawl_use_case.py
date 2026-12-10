from p2pwatch.application.ports.driving.summarize_crawl_use_case import (
    CrawlSummary,
    SummarizeCrawlUseCase,
)


class FakeSummarizeCrawlUseCase(SummarizeCrawlUseCase):
    """Summarizes the crawl as it is given."""

    def __init__(self, crawl_summary: CrawlSummary) -> None:
        self._crawl_summary = crawl_summary

    def summarize_crawl(self) -> CrawlSummary:
        return self._crawl_summary
