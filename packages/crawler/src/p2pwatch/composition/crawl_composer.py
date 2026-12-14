"""``CrawlComposer``: what lives while the crawl's databases, client and webui are open, its jobs
included, each piece built once, at its first read."""

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import timedelta
from pathlib import PurePath

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.asyncio_pending_notification_store import (
    AsyncioPendingNotificationStore,
)
from p2pwatch.adapters.driven.observability.observability_event_dispatcher import (
    ObservabilityEventDispatcher,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_backoff_state_store import (
    SqliteBackoffStateStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_scan_reader import (
    SqliteCatalogScanReader,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_observation_store import (
    SqliteSourceObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_tracked_download_store import (
    SqliteTrackedDownloadStore,
)
from p2pwatch.adapters.driven.shutil_free_space_meter import ShutilFreeSpaceMeter
from p2pwatch.adapters.driven.stdlib_logger import StdlibLogger
from p2pwatch.application.crawler_lifecycle import CrawlerLifecycle
from p2pwatch.application.ports.driven.download_action_reader import DownloadActionReader
from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.application.ports.driven.jitter_generator import JitterGenerator
from p2pwatch.application.ports.driven.loop_watchdog import LoopWatchdog
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.node_metric_writer import NodeMetricWriter
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.ports.driven.open_alert_writer import OpenAlertWriter
from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.application.ports.driven.status_reading_writer import StatusReadingWriter
from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.ports.driven.webui_thread import WebuiThread
from p2pwatch.application.steps.activity_progress import ActivityProgress
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.backoff_saver import BackoffSaver
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.application.steps.cataloguer import Cataloguer
from p2pwatch.application.steps.download_action_applier import DownloadActionApplier
from p2pwatch.application.steps.download_cycle import DownloadCycle
from p2pwatch.application.steps.download_decider import DownloadDecider
from p2pwatch.application.steps.download_labeler import DownloadLabeler
from p2pwatch.application.steps.download_starter import DownloadStarter
from p2pwatch.application.steps.download_tracker import DownloadTracker
from p2pwatch.application.steps.file_evaluator import FileEvaluator
from p2pwatch.application.steps.job import SupervisedJob
from p2pwatch.application.steps.keyword_search import KeywordSearch
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.search_worker import SEARCH_BUDGET_SECONDS, SearchWorker
from p2pwatch.application.steps.source_watcher import SourceWatcher
from p2pwatch.application.steps.stall_watch import StallWatch
from p2pwatch.application.steps.status_watcher import StatusWatcher
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.application.steps.webui_thread_watch import WebuiThreadWatch
from p2pwatch.composition.job_time_limits import TIME_LIMIT_MARGIN, AmuleJobTimeLimits
from p2pwatch.composition.locked_cached_property import LockedCachedProperty
from p2pwatch.domain.crawler_config import DownloadConfig, LoadedConfig
from p2pwatch.domain.download.disk_space import download_disk_dependency
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.observability.notification_destination import NotificationDestination
from p2pwatch.domain.observability.notification_sends import notification_destination_dependencies
from p2pwatch.domain.status_reading import channel_dependency, client_dependency
from p2pwatch.domain.watched_activity import WatchedCrawl, WatchedDownloads

# One INFO progress line per this many files, so a long sweep visibly advances.
_REEVALUATION_PROGRESS_EVERY_FILES = 200
WEBUI_START_TIMEOUT_SECONDS = 5.0
# uvicorn polls ``should_exit`` every 0.1 s, so the join normally returns well within its bound.
WEBUI_JOIN_TIMEOUT_SECONDS = 5.0


class CrawlComposer:
    """Builds the crawl on its two databases' connections, its entered client and its webui, from
    the process's pieces: its jobs, their supervisor and its lifecycle."""

    def __init__(
        self,
        config: LoadedConfig,
        *,
        client_name: ClientName,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        amule_client: AmuleApiClient,
        webui_thread: WebuiThread,
        node_id: NodeId,
        wall_clock: WallClock,
        monotonic_clock: MonotonicClock,
        waker: Waker,
        jitter_generator: JitterGenerator,
        engine: MatchingEngine,
        status_reading_writer: StatusReadingWriter,
        node_metric_writer: NodeMetricWriter,
        open_alert_writer: OpenAlertWriter,
        download_action_reader: DownloadActionReader,
        download_action_writer: DownloadActionWriter,
        shutdown_request_reader: ShutdownRequestReader,
        loop_watchdog: LoopWatchdog,
        notifier: Notifier,
        last_sends_notifier: Notifier,
    ) -> None:
        self._config = config
        self._crawler_config = config.crawler_config
        self._client_name = client_name
        self._catalog = catalog
        self._local = local
        self._amule_client = amule_client
        self._webui_thread = webui_thread
        self._node_id = node_id
        self._wall_clock = wall_clock
        self._monotonic_clock = monotonic_clock
        self._waker = waker
        self._jitter_generator = jitter_generator
        self._engine = engine
        self._status_reading_writer = status_reading_writer
        self._node_metric_writer = node_metric_writer
        self._open_alert_writer = open_alert_writer
        self._download_action_reader = download_action_reader
        self._download_action_writer = download_action_writer
        self._shutdown_request_reader = shutdown_request_reader
        self._loop_watchdog = loop_watchdog
        self._notifier = notifier
        self._last_sends_notifier = last_sends_notifier

    @LockedCachedProperty
    def observation_store(self) -> SqliteObservationStore:
        return SqliteObservationStore(self._catalog)

    @LockedCachedProperty
    def decision_store(self) -> SqliteDecisionStore:
        return SqliteDecisionStore(self._catalog)

    @LockedCachedProperty
    def source_observation_store(self) -> SqliteSourceObservationStore:
        return SqliteSourceObservationStore(self._catalog)

    @LockedCachedProperty
    def backoff_state_store(self) -> SqliteBackoffStateStore:
        return SqliteBackoffStateStore(self._local)

    @LockedCachedProperty
    def tracked_download_store(self) -> SqliteTrackedDownloadStore:
        return SqliteTrackedDownloadStore(self._local)

    @LockedCachedProperty
    def backoff(self) -> BackoffRegistry:
        """Every search's backoff, the client's and each channel's, which a failure earns."""
        backoff = self._crawler_config.search.backoff
        return BackoffRegistry(
            BackoffPolicy(
                base_seconds=backoff.base_seconds,
                cap_seconds=backoff.cap_seconds,
                factor=backoff.factor,
                jitter_ratio=backoff.jitter_ratio,
            ),
            wall_clock=self._wall_clock,
            monotonic_clock=self._monotonic_clock,
            jitter_generator=self._jitter_generator,
            backoff_state_reader=self.backoff_state_store,
        )

    @LockedCachedProperty
    def file_evaluator(self) -> FileEvaluator:
        return FileEvaluator(
            observation_reader=self.observation_store,
            decision_writer=self.decision_store,
            decision_reader=self.decision_store,
            engine=self._engine,
            waker=self._waker,
            event_dispatcher=self.event_dispatcher,
            wall_clock=self._wall_clock,
            node_id=self._node_id,
        )

    @LockedCachedProperty
    def pending_notification_store(self) -> AsyncioPendingNotificationStore:
        return AsyncioPendingNotificationStore()

    @LockedCachedProperty
    def event_dispatcher(self) -> ObservabilityEventDispatcher:
        return ObservabilityEventDispatcher(
            logger=StdlibLogger(ObservabilityEventDispatcher.__module__),
            node_metric_writer=self._node_metric_writer,
            pending_notification_writer=self.pending_notification_store,
            destinations=tuple(self.destination_dependencies),
        )

    @LockedCachedProperty
    def node_health(self) -> NodeHealth:
        return NodeHealth(
            logger=StdlibLogger(NodeHealth.__module__),
            event_dispatcher=self.event_dispatcher,
            open_alert_writer=self._open_alert_writer,
            wall_clock=self._wall_clock,
        )

    @LockedCachedProperty
    def destination_dependencies(self) -> Mapping[NotificationDestination, ExternalDependency]:
        """The dependency of each destination the jobs' notifier sends to, such as a Discord
        webhook."""
        return notification_destination_dependencies(
            self._notifier.destinations(), node_id=self._node_id
        )

    @LockedCachedProperty
    def channel_dependencies(self) -> Mapping[Channel, ExternalDependency]:
        """Each channel's dependency, its readings and the refusals of its searches recorded on
        it."""
        return {
            channel: channel_dependency(
                client_name=self._client_name,
                channel=channel,
                status_interval=self._crawler_config.health.client_status_interval,
                node_id=self._node_id,
            )
            for channel in self._amule_client.channels()
        }

    @LockedCachedProperty
    def activity_progress(self) -> ActivityProgress:
        return ActivityProgress(monotonic_clock=self._monotonic_clock)

    @LockedCachedProperty
    def time_limits(self) -> AmuleJobTimeLimits:
        """The time limits of the jobs over the client, on the bound of its requests."""
        return AmuleJobTimeLimits(
            request_bound=self._amule_client.request_bound,
            search_budget=timedelta(seconds=SEARCH_BUDGET_SECONDS),
            keywords=self._keywords,
        )

    @LockedCachedProperty
    def jobs(self) -> tuple[SupervisedJob, ...]:
        """The webui's thread watch, the status reading, the tracking on a node that downloads, the
        searches, the stall watch, then a notifier's job per destination: the supervisor's order."""
        download = self._crawler_config.download
        return (
            self._webui_thread_watch(),
            self._status_reading(),
            *(() if download is None else self._tracking(download)),
            *self._searches(),
            self._stall_watch(),
            *self._notifier_jobs(),
        )

    @LockedCachedProperty
    def supervisor(self) -> Supervisor:
        return Supervisor(
            jobs=self.jobs,
            shutdown_request_reader=self._shutdown_request_reader,
            monotonic_clock=self._monotonic_clock,
            node_health=self.node_health,
            node_id=self._node_id,
            logger=StdlibLogger(Supervisor.__module__),
        )

    @LockedCachedProperty
    def lifecycle(self) -> CrawlerLifecycle:
        """The crawl from its start to its stop, its last sends through a notifier of their own."""
        return CrawlerLifecycle(
            node_id=self._node_id,
            event_dispatcher=self.event_dispatcher,
            catalog_reevaluator=CatalogReevaluator(
                file_evaluator=self.file_evaluator,
                catalog_scan_reader=SqliteCatalogScanReader(self._catalog),
                progress_every_files=_REEVALUATION_PROGRESS_EVERY_FILES,
                shutdown_request_reader=self._shutdown_request_reader,
                monotonic_clock=self._monotonic_clock,
                event_dispatcher=self.event_dispatcher,
                node_id=self._node_id,
                logger=StdlibLogger(CatalogReevaluator.__module__),
            ),
            backoff=self.backoff,
            download_enabled=self._crawler_config.download is not None,
            supervisor=self.supervisor,
            notification_senders=self._notification_senders(self._last_sends_notifier),
            # Armed by the run alone, so after the copy and the migrations, which hold the loop.
            loop_watchdog=self._loop_watchdog,
            logger=StdlibLogger(CrawlerLifecycle.__module__),
        )

    @property
    def _keywords(self) -> Sequence[Keyword]:
        return [Keyword(keyword) for keyword in self._crawler_config.search.keywords]

    def _webui_thread_watch(self) -> SupervisedJob:
        return SupervisedJob(
            job=WebuiThreadWatch(
                webui_thread=self._webui_thread,
                monotonic_clock=self._monotonic_clock,
            ),
            # A relaunch: the latest thread's join, then a new one's start.
            time_limit=timedelta(seconds=WEBUI_JOIN_TIMEOUT_SECONDS + WEBUI_START_TIMEOUT_SECONDS)
            + TIME_LIMIT_MARGIN,
        )

    def _status_reading(self) -> SupervisedJob:
        status_interval = self._crawler_config.health.client_status_interval
        return SupervisedJob(
            job=StatusWatcher(
                client_name=self._client_name,
                client=self._amule_client,
                wall_clock=self._wall_clock,
                monotonic_clock=self._monotonic_clock,
                event_dispatcher=self.event_dispatcher,
                status_reading_writer=self._status_reading_writer,
                node_health=self.node_health,
                client_dependency=client_dependency(
                    self._client_name, status_interval=status_interval, node_id=self._node_id
                ),
                channel_dependencies=self.channel_dependencies,
                status_interval=status_interval,
            ),
            time_limit=self.time_limits.of_status_reading(),
        )

    def _tracking(self, download: DownloadConfig) -> list[SupervisedJob]:
        """The download and source tracking, sharing the catalog's stores and local.db's: one
        writer, on the event loop."""
        labeler = DownloadLabeler(
            observation_reader=self.observation_store,
            decision_reader=self.decision_store,
            tracked_download_reader=self.tracked_download_store,
            targets=self._config.targets,
        )
        tracker = DownloadTracker(
            tracked_download_writer=self.tracked_download_store,
            tracked_download_reader=self.tracked_download_store,
            download_labeler=labeler,
            lost_after=download.lost_after,
            wall_clock=self._wall_clock,
            monotonic_clock=self._monotonic_clock,
            event_dispatcher=self.event_dispatcher,
            node_id=self._node_id,
            logger=StdlibLogger(DownloadTracker.__module__),
        )
        return [
            SupervisedJob(
                job=DownloadCycle(
                    client_name=self._client_name,
                    download_client=self._amule_client,
                    download_action_applier=DownloadActionApplier(
                        download_action_reader=self._download_action_reader,
                        download_action_writer=self._download_action_writer,
                        tracked_download_reader=self.tracked_download_store,
                        tracked_download_writer=self.tracked_download_store,
                        download_client=self._amule_client,
                        logger=StdlibLogger(DownloadActionApplier.__module__),
                    ),
                    download_action_reader=self._download_action_reader,
                    download_tracker=tracker,
                    download_decider=DownloadDecider(
                        free_space_meter=ShutilFreeSpaceMeter(),
                        output_directory=PurePath(download.output_directory),
                        min_free_bytes=download.min_free_bytes,
                        decision_reader=self.decision_store,
                        observation_reader=self.observation_store,
                        tracked_download_writer=self.tracked_download_store,
                        tracked_download_reader=self.tracked_download_store,
                        targets=self._config.targets,
                        download_tracker=tracker,
                        wall_clock=self._wall_clock,
                        event_dispatcher=self.event_dispatcher,
                        node_health=self.node_health,
                        download_disk_dependency=download_disk_dependency(
                            self._client_name,
                            min_free_bytes=download.min_free_bytes,
                            node_id=self._node_id,
                        ),
                        logger=StdlibLogger(DownloadDecider.__module__),
                    ),
                    download_starter=DownloadStarter(
                        client_name=self._client_name,
                        download_client=self._amule_client,
                        tracked_download_writer=self.tracked_download_store,
                        tracked_download_reader=self.tracked_download_store,
                        observation_reader=self.observation_store,
                        event_dispatcher=self.event_dispatcher,
                        node_id=self._node_id,
                        logger=StdlibLogger(DownloadStarter.__module__),
                    ),
                    activity_progress=self.activity_progress,
                    poll_interval_seconds=download.poll_interval_seconds,
                    monotonic_clock=self._monotonic_clock,
                    waker=self._waker,
                    logger=StdlibLogger(DownloadCycle.__module__),
                ),
                time_limit=self.time_limits.of_tracking(),
            ),
            SupervisedJob(
                job=SourceWatcher(
                    client_name=self._client_name,
                    download_client=self._amule_client,
                    source_client=self._amule_client,
                    tracked_download_reader=self.tracked_download_store,
                    source_observation_writer=self.source_observation_store,
                    source_observation_reader=self.source_observation_store,
                    download_labeler=labeler,
                    reappeared_after=download.reappeared_after,
                    sources_interval=download.sources_interval,
                    time_between_source_reads=download.time_between_source_reads,
                    wall_clock=self._wall_clock,
                    monotonic_clock=self._monotonic_clock,
                    event_dispatcher=self.event_dispatcher,
                    node_id=self._node_id,
                    logger=StdlibLogger(SourceWatcher.__module__),
                ),
                time_limit=self.time_limits.of_tracking(),
            ),
        ]

    def _searches(self) -> list[SupervisedJob]:
        """Each keyword on each channel, every search through one worker and one backoff saver."""
        search_worker = SearchWorker(
            client_name=self._client_name,
            client=self._amule_client,
            backoff=self.backoff,
            cataloguer=Cataloguer(
                observation_writer=self.observation_store,
                file_evaluator=self.file_evaluator,
                event_dispatcher=self.event_dispatcher,
                wall_clock=self._wall_clock,
                node_id=self._node_id,
                logger=StdlibLogger(Cataloguer.__module__),
            ),
            event_dispatcher=self.event_dispatcher,
            logger=StdlibLogger(SearchWorker.__module__),
        )
        backoff_saver = BackoffSaver(
            backoff=self.backoff,
            backoff_state_writer=self.backoff_state_store,
            logger=StdlibLogger(BackoffSaver.__module__),
        )
        return [
            SupervisedJob(
                job=KeywordSearch(
                    keyword=keyword,
                    channel=channel,
                    search_worker=search_worker,
                    backoff_saver=backoff_saver,
                    monotonic_clock=self._monotonic_clock,
                    node_health=self.node_health,
                    channel_dependency=self.channel_dependencies[channel],
                    activity_progress=self.activity_progress,
                ),
                time_limit=self.time_limits.of_search(keyword, channel=channel),
            )
            for channel in search_worker.channels
            for keyword in self._keywords
        ]

    def _stall_watch(self) -> SupervisedJob:
        """The crawl on each channel watched, the downloads too on a node that downloads."""
        crawl = [
            WatchedCrawl(client_name=self._client_name, channel=channel)
            for channel in self._amule_client.channels()
        ]
        downloading = self._crawler_config.download is not None
        downloads = [WatchedDownloads(client_name=self._client_name)] if downloading else []
        health = self._crawler_config.health
        return SupervisedJob(
            job=StallWatch(
                client_name=self._client_name,
                watched=(*crawl, *downloads),
                activity_progress=self.activity_progress,
                node_health=self.node_health,
                monotonic_clock=self._monotonic_clock,
                node_id=self._node_id,
                look_interval=health.client_status_interval,
                no_progress_alert_after=health.no_progress_alert_after,
            ),
            # Its iteration awaits nothing: the margin alone.
            time_limit=TIME_LIMIT_MARGIN,
        )

    def _notifier_jobs(self) -> list[SupervisedJob]:
        """One per destination, so that one never answering holds no other's sends: one send per
        iteration."""
        time_limit = timedelta(seconds=self._notification_timeout_seconds) + TIME_LIMIT_MARGIN
        return [
            SupervisedJob(job=sender, time_limit=time_limit)
            for sender in self._notification_senders(self._notifier)
        ]

    def _notification_senders(self, notifier: Notifier) -> list[NotificationSender]:
        """One per destination, sending what the outbox left for it through ``notifier``."""
        return [
            NotificationSender(
                destination=destination,
                pending_notification_reader=self.pending_notification_store,
                pending_notification_writer=self.pending_notification_store,
                notifier=notifier,
                notification_timeout_seconds=self._notification_timeout_seconds,
                node_health=self.node_health,
                destination_dependencies=self.destination_dependencies,
                logger=StdlibLogger(NotificationSender.__module__),
            )
            for destination in self.destination_dependencies
        ]

    @property
    def _notification_timeout_seconds(self) -> float:
        return self._crawler_config.observability.notification_timeout_seconds
