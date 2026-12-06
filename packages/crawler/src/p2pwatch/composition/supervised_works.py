"""The works the supervisor runs over the node's aMule client, such as its status reading and its
searches, each built by its class, in the order it starts them."""

from collections.abc import Sequence

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.stdlib_logger import StdlibLogger
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.status_reading_writer import StatusReadingWriter
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.application.steps.backoff_registry import BackoffRegistry
from p2pwatch.application.steps.backoff_saver import BackoffSaver
from p2pwatch.application.steps.cataloguer import Cataloguer
from p2pwatch.application.steps.function_progress import FunctionProgress
from p2pwatch.application.steps.keyword_search import KeywordSearch
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.observability_dispatcher import EventDispatch
from p2pwatch.application.steps.search_worker import SearchWorker
from p2pwatch.application.steps.stall_watch import StallWatch
from p2pwatch.application.steps.status_watcher import StatusWatcher
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.amule_client_works import DownloadSteps
from p2pwatch.composition.work_time_limits import TIME_LIMIT_MARGIN, AmuleWorkTimeLimits
from p2pwatch.domain.crawler_config import HealthConfig
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword, NodeId
from p2pwatch.domain.status_reading import channel_dependency, client_dependency
from p2pwatch.domain.watched_function import WatchedCrawl, WatchedDownloads


def supervised_works(
    *,
    amule_client: AmuleApiClient,
    client_name: ClientName,
    channels: Sequence[Channel],
    keywords: Sequence[str],
    download_steps: DownloadSteps | None,
    backoff: BackoffRegistry,
    backoff_saver: BackoffSaver,
    cataloguer: Cataloguer,
    status_reading_writer: StatusReadingWriter,
    node_health: NodeHealth,
    dispatch: EventDispatch,
    wall_clock: WallClock,
    monotonic_clock: MonotonicClock,
    time_limits: AmuleWorkTimeLimits,
    health: HealthConfig,
    node_id: NodeId,
) -> list[SupervisedWork]:
    """The status reading, the tracking unless ``download_steps`` is ``None``, the searches, which
    send their requests last, then the stall watch, which sends none."""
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
        cataloguer=cataloguer,
        dispatch=dispatch,
        logger=StdlibLogger(SearchWorker.__module__),
    )
    crawl = [WatchedCrawl(client_name=client_name, channel=channel) for channel in channels]
    downloads = [] if download_steps is None else [WatchedDownloads(client_name=client_name)]
    return [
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
        *(
            ()
            if download_steps is None
            else download_steps.works_over(
                amule_client,
                time_limit=time_limits.of_tracking(),
                function_progress=function_progress,
            )
        ),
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
    ]
