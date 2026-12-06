"""Every work the supervisor runs, such as the status reading of the node's aMule client and its
searches, each built by its class, in the order it starts them."""

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import timedelta

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_source_point_store import (
    SqliteSourcePointStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_tracked_download_store import (
    SqliteTrackedDownloadStore,
)
from p2pwatch.adapters.driven.shutil_free_space_meter import ShutilFreeSpaceMeter
from p2pwatch.adapters.driven.stdlib_logger import StdlibLogger
from p2pwatch.application.ports.driven.backoff_state_writer import BackoffStateWriter
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.ports.driven.status_reading_writer import StatusReadingWriter
from p2pwatch.application.ports.driven.waker import Waker
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.backoff_registry import BackoffRegistry
from p2pwatch.application.steps.backoff_saver import BackoffSaver
from p2pwatch.application.steps.cataloguer import Cataloguer
from p2pwatch.application.steps.download_cycle import DownloadCycle
from p2pwatch.application.steps.download_decider import DownloadDecider
from p2pwatch.application.steps.download_labeler import DownloadLabeler
from p2pwatch.application.steps.download_starter import DownloadStarter
from p2pwatch.application.steps.download_tracker import DownloadTracker
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.function_progress import FunctionProgress
from p2pwatch.application.steps.keyword_search import KeywordSearch
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.observability_dispatcher import EventDispatch
from p2pwatch.application.steps.search_worker import SearchWorker
from p2pwatch.application.steps.source_watcher import SourceWatcher
from p2pwatch.application.steps.stall_watch import StallWatch
from p2pwatch.application.steps.status_watcher import StatusWatcher
from p2pwatch.application.steps.webui_thread_watch import (
    WebuiRelaunch,
    WebuiThreadAlive,
    WebuiThreadWatch,
)
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.served_webui import (
    WEBUI_JOIN_TIMEOUT_SECONDS,
    WEBUI_START_TIMEOUT_SECONDS,
)
from p2pwatch.composition.work_time_limits import TIME_LIMIT_MARGIN, AmuleWorkTimeLimits
from p2pwatch.domain.crawler_config import DownloadConfig, HealthConfig
from p2pwatch.domain.download.disk_space import download_disk_dependency
from p2pwatch.domain.health.external_dependency import ExternalDependency
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword, NodeId
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.observability.notification_service import NotificationService
from p2pwatch.domain.status_reading import channel_dependency, client_dependency
from p2pwatch.domain.watched_function import WatchedCrawl, WatchedDownloads


def supervised_works(
    *,
    webui_thread_alive: WebuiThreadAlive,
    relaunch_webui: WebuiRelaunch,
    amule_client: AmuleApiClient,
    client_name: ClientName,
    channels: Sequence[Channel],
    keywords: Sequence[str],
    download_config: DownloadConfig | None,
    targets: Sequence[TargetSegment],
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
    observation_store: SqliteObservationStore,
    decision_store: SqliteDecisionStore,
    backoff: BackoffRegistry,
    backoff_state_writer: BackoffStateWriter,
    file_judge: FileJudge,
    status_reading_writer: StatusReadingWriter,
    node_health: NodeHealth,
    dispatch: EventDispatch,
    outbox: NotificationOutbox,
    notifier: Notifier,
    service_dependencies: Mapping[NotificationService, ExternalDependency],
    notification_timeout_seconds: float,
    waker: Waker,
    wall_clock: WallClock,
    monotonic_clock: MonotonicClock,
    time_limits: AmuleWorkTimeLimits,
    health: HealthConfig,
    node_id: NodeId,
) -> list[SupervisedWork]:
    """The webui's thread watch, the status reading, the tracking unless ``download_config`` is
    ``None``, the searches, the stall watch, then one notifier's work per service."""
    # Each channel's readings and the refusals of its searches are recorded on one part.
    channel_dependencies = {
        channel: channel_dependency(
            client_name=client_name,
            channel=channel,
            status_interval=health.client_status_interval,
            node_id=node_id,
        )
        for channel in channels
    }
    function_progress = FunctionProgress(monotonic_clock=monotonic_clock)
    search_worker = SearchWorker(
        client_name=client_name,
        client=amule_client,
        backoff=backoff,
        cataloguer=Cataloguer(
            observation_writer=observation_store,
            file_judge=file_judge,
            dispatch=dispatch,
            wall_clock=wall_clock,
            node_id=node_id,
            logger=StdlibLogger(Cataloguer.__module__),
        ),
        dispatch=dispatch,
        logger=StdlibLogger(SearchWorker.__module__),
    )
    backoff_saver = BackoffSaver(
        backoff=backoff,
        backoff_state_writer=backoff_state_writer,
        logger=StdlibLogger(BackoffSaver.__module__),
    )
    crawl = [WatchedCrawl(client_name=client_name, channel=channel) for channel in channels]
    tracking: list[SupervisedWork] = []
    if download_config is not None:
        # Both share ``local_connection`` and the catalog's stores: one writer, on the event loop.
        tracked_download_store = SqliteTrackedDownloadStore(local_connection)
        source_point_store = SqliteSourcePointStore(catalog_connection)
        labeler = DownloadLabeler(
            observation_reader=observation_store,
            decision_reader=decision_store,
            tracked_download_reader=tracked_download_store,
            targets=targets,
        )
        tracker = DownloadTracker(
            tracked_download_writer=tracked_download_store,
            tracked_download_reader=tracked_download_store,
            download_labeler=labeler,
            lost_after=download_config.lost_after,
            wall_clock=wall_clock,
            monotonic_clock=monotonic_clock,
            dispatch=dispatch,
            node_id=node_id,
            logger=StdlibLogger(DownloadTracker.__module__),
        )
        tracking = [
            SupervisedWork(
                work=DownloadCycle(
                    client_name=client_name,
                    download_client=amule_client,
                    download_tracker=tracker,
                    download_decider=DownloadDecider(
                        free_space_meter=ShutilFreeSpaceMeter(download_config.output_directory),
                        min_free_bytes=download_config.min_free_bytes,
                        decision_reader=decision_store,
                        observation_reader=observation_store,
                        tracked_download_writer=tracked_download_store,
                        tracked_download_reader=tracked_download_store,
                        targets=targets,
                        download_tracker=tracker,
                        wall_clock=wall_clock,
                        dispatch=dispatch,
                        node_health=node_health,
                        download_disk_dependency=download_disk_dependency(
                            client_name,
                            min_free_bytes=download_config.min_free_bytes,
                            node_id=node_id,
                        ),
                        logger=StdlibLogger(DownloadDecider.__module__),
                    ),
                    download_starter=DownloadStarter(
                        client_name=client_name,
                        download_client=amule_client,
                        tracked_download_writer=tracked_download_store,
                        tracked_download_reader=tracked_download_store,
                        observation_reader=observation_store,
                        dispatch=dispatch,
                        node_id=node_id,
                        logger=StdlibLogger(DownloadStarter.__module__),
                    ),
                    function_progress=function_progress,
                    poll_interval_seconds=download_config.poll_interval_seconds,
                    monotonic_clock=monotonic_clock,
                    waker=waker,
                    logger=StdlibLogger(DownloadCycle.__module__),
                ),
                time_limit=time_limits.of_tracking(),
            ),
            SupervisedWork(
                work=SourceWatcher(
                    client_name=client_name,
                    download_client=amule_client,
                    source_client=amule_client,
                    tracked_download_reader=tracked_download_store,
                    source_point_writer=source_point_store,
                    source_point_reader=source_point_store,
                    download_labeler=labeler,
                    reappeared_after=download_config.reappeared_after,
                    sources_interval=download_config.sources_interval,
                    time_between_source_reads=download_config.time_between_source_reads,
                    wall_clock=wall_clock,
                    monotonic_clock=monotonic_clock,
                    dispatch=dispatch,
                    node_id=node_id,
                    logger=StdlibLogger(SourceWatcher.__module__),
                ),
                time_limit=time_limits.of_tracking(),
            ),
        ]
    downloads = [] if download_config is None else [WatchedDownloads(client_name=client_name)]
    return [
        # A relaunch: the latest thread's join, then a new one's start.
        SupervisedWork(
            work=WebuiThreadWatch(
                thread_alive=webui_thread_alive,
                relaunch=relaunch_webui,
                monotonic_clock=monotonic_clock,
            ),
            time_limit=timedelta(seconds=WEBUI_JOIN_TIMEOUT_SECONDS + WEBUI_START_TIMEOUT_SECONDS)
            + TIME_LIMIT_MARGIN,
        ),
        SupervisedWork(
            work=StatusWatcher(
                client_name=client_name,
                client=amule_client,
                wall_clock=wall_clock,
                monotonic_clock=monotonic_clock,
                dispatch=dispatch,
                status_reading_writer=status_reading_writer,
                node_health=node_health,
                client_dependency=client_dependency(
                    client_name, status_interval=health.client_status_interval, node_id=node_id
                ),
                channel_dependencies=channel_dependencies,
                status_interval=health.client_status_interval,
            ),
            time_limit=time_limits.of_status_reading(),
        ),
        *tracking,
        *(
            SupervisedWork(
                work=KeywordSearch(
                    keyword=keyword,
                    channel=channel,
                    search_worker=search_worker,
                    backoff_saver=backoff_saver,
                    monotonic_clock=monotonic_clock,
                    node_health=node_health,
                    channel_dependency=channel_dependencies[channel],
                    function_progress=function_progress,
                ),
                time_limit=time_limits.of_search(keyword, channel=channel),
            )
            for channel in search_worker.channels
            for keyword in map(Keyword, keywords)
        ),
        # Its turn awaits nothing: the margin alone.
        SupervisedWork(
            work=StallWatch(
                client_name=client_name,
                watched=(*crawl, *downloads),
                function_progress=function_progress,
                node_health=node_health,
                monotonic_clock=monotonic_clock,
                node_id=node_id,
                look_interval=health.client_status_interval,
                no_progress_alert_after=health.no_progress_alert_after,
            ),
            time_limit=TIME_LIMIT_MARGIN,
        ),
        # One per service, so that one never answering holds no other's sends: one send per turn.
        *(
            SupervisedWork(
                work=NotificationSender(
                    service=service,
                    outbox=outbox,
                    notifier=notifier,
                    notification_timeout_seconds=notification_timeout_seconds,
                    node_health=node_health,
                    service_dependencies=service_dependencies,
                    logger=StdlibLogger(NotificationSender.__module__),
                ),
                time_limit=timedelta(seconds=notification_timeout_seconds) + TIME_LIMIT_MARGIN,
            )
            for service in service_dependencies
        ),
    ]
