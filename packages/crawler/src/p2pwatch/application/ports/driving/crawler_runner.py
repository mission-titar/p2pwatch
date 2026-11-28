"""``CrawlerRunner``: runs the crawler a node's config describes, until it is stopped."""

from abc import ABC, abstractmethod
from pathlib import PurePath


class CrawlerRunner(ABC):
    """Crawls with the three config files, until a signal, the webui or a restart stops it."""

    @abstractmethod
    async def run_crawler(
        self, *, config_path: PurePath, targets_path: PurePath, matcher_path: PurePath
    ) -> None:
        """Raises ``InvalidConfigError`` on a refused config, ``OutOfSpaceError`` short of disk
        space for a database's opening, ``HeldDatabaseError`` for a database another process
        holds, ``RefusedDatabaseError`` for one it cannot open or migrate,
        ``ShutdownDeadlineError`` once the shutdown deadline fired, ``CrawlerRestartError`` once it
        stopped for a restart, such as the crawl lost, every search failing."""
