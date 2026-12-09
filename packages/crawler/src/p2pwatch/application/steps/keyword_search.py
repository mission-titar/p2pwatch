"""``KeywordSearch``: one keyword searched on one channel of one client, such as "keroro" on Kad,
again as soon as the channel may; the client spaces its own starts, the core sets no interval."""

from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.steps.activity_progress import ActivityProgress
from p2pwatch.application.steps.backoff_saver import BackoffSaver
from p2pwatch.application.steps.job import Job
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.search_worker import SearchWorker
from p2pwatch.domain.client_errors import SearchFailedError
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.identifiers import Channel, Keyword
from p2pwatch.domain.status_reading import SEARCHES_FAILED
from p2pwatch.domain.watched_activity import WatchedCrawl


class KeywordSearch(Job):
    """Searches one keyword on one channel, such as "keroro" on Kad, each iteration once neither
    the client nor the channel is backed off."""

    def __init__(
        self,
        *,
        keyword: Keyword,
        channel: Channel,
        search_worker: SearchWorker,
        backoff_saver: BackoffSaver,
        monotonic_clock: MonotonicClock,
        node_health: NodeHealth,
        channel_dependency: ExternalDependency,
        activity_progress: ActivityProgress,
    ) -> None:
        self._keyword = keyword
        self._channel = channel
        self._search_worker = search_worker
        self._backoff_saver = backoff_saver
        self._monotonic_clock = monotonic_clock
        self._node_health = node_health
        self._channel_dependency = channel_dependency
        self._activity_progress = activity_progress
        self._activity = WatchedCrawl(client_name=search_worker.client_name, channel=channel)

    def __str__(self) -> str:
        return f"search '{self._keyword}' {self._search_worker.client_name} {self._channel}"

    async def wait_for_next_iteration(self) -> None:
        """Waits until neither the client nor the channel is backed off, so a backoff the previous
        run saved delays the first search too."""
        # Checked again after each sleep: another search may have backed them off meanwhile.
        while (wait := self._search_worker.time_until_ready(self._channel)) > timedelta(0):
            await self._monotonic_clock.sleep(wait)

    async def run_once(self) -> None:
        """Searches the keyword once, then saves the backoff if the search changed it, a failed
        search included, records on the channel whether the network refused the search, and the
        crawl's progress on the channel once a file of its answer is recorded, or no result is in
        it."""
        # aMule unreachable or refusing our password records nothing: the network said nothing.
        try:
            with self._backoff_saver.saving():
                progressed = await self._search_worker.search(self._keyword, channel=self._channel)
        except SearchFailedError:
            await self._record_searches_failed(detected=True)
            raise
        await self._record_searches_failed(detected=False)
        if progressed:
            self._activity_progress.record_progress(self._activity)

    async def _record_searches_failed(self, *, detected: bool) -> None:
        await self._node_health.record(
            on=self._channel_dependency, rule=SEARCHES_FAILED, detected=detected
        )
