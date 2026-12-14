import threading

from p2pwatch.application.ports.driving.summarize_crawl_use_case import (
    CrawlSummary,
    SummarizeCrawlUseCase,
)


class FakeHeldSummarizeCrawlUseCase(SummarizeCrawlUseCase):
    """Summarizes the crawl as it is given once ``release`` is set, or ``timeout_seconds`` after
    its call; ``reading`` is set while it waits, ``released`` tells whether ``release`` ended it."""

    def __init__(
        self, crawl_summary: CrawlSummary, *, release: threading.Event, timeout_seconds: float
    ) -> None:
        self._crawl_summary = crawl_summary
        self._release = release
        self._timeout_seconds = timeout_seconds
        self.reading = threading.Event()
        self.released = False

    def summarize_crawl(self) -> CrawlSummary:
        self.reading.set()
        self.released = self._release.wait(self._timeout_seconds)
        return self._crawl_summary
