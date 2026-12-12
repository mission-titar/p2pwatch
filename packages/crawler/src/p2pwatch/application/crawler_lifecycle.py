"""``CrawlerLifecycle``: the root of the crawler's graph, which the composition runs once built."""

from collections.abc import Sequence

from p2pwatch.application.ports.driven.event_dispatcher import EventDispatcher
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.loop_watchdog import LoopWatchdog
from p2pwatch.application.steps.backoff_registry import BackoffRegistry
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.application.steps.notification_sender import NotificationSender, empty_the_outbox
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import CrawlerStarted


class CrawlerLifecycle:
    """Under its loop's watchdog, resumes the saved backoffs, announces the node online,
    re-evaluates the catalog, has the supervisor run every job, then sends the notifications
    left."""

    def __init__(
        self,
        *,
        node_id: NodeId,
        event_dispatcher: EventDispatcher,
        catalog_reevaluator: CatalogReevaluator,
        backoff: BackoffRegistry,
        download_enabled: bool,
        supervisor: Supervisor,
        notification_senders: Sequence[NotificationSender],
        loop_watchdog: LoopWatchdog,
        logger: Logger,
    ) -> None:
        self._node_id = node_id
        self._event_dispatcher = event_dispatcher
        self._catalog_reevaluator = catalog_reevaluator
        self._backoff = backoff
        self._download_enabled = download_enabled
        self._supervisor = supervisor
        self._notification_senders = notification_senders
        self._loop_watchdog = loop_watchdog
        self._logger = logger

    async def run(self) -> None:
        """Runs until the shutdown is requested, then sends what the outbox holds."""
        with self._loop_watchdog.exit_if_the_loop_freezes():
            await self._run()

    async def _run(self) -> None:
        self._backoff.resume_waits()
        self._logger.info("crawler started: node_id=%s", self._node_id)
        if self._download_enabled:
            self._logger.info("download enabled: download jobs armed")
        self._event_dispatcher.dispatch(
            CrawlerStarted(download_enabled=self._download_enabled, node_id=self._node_id)
        )
        # Before the jobs, so the first search's tier actions (download wake, notify) see the
        # current policy.
        await self._catalog_reevaluator.reevaluate()
        await self._supervisor.supervise()
        await empty_the_outbox(self._notification_senders)
