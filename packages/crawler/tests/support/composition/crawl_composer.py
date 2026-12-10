"""The crawl's composer as the tests build it, on doubles of what it receives, the virtual loop's
clocks among them: the node ``n1``, its one aMule client named ``amuled``, its webui's thread
running."""

import asyncio
import sqlite3
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.config.crawler_config import read_matcher_config, read_targets
from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.composition.crawl_composer import CrawlComposer
from p2pwatch.domain.crawler_config import (
    BackoffConfig,
    CrawlerConfig,
    DownloadConfig,
    HealthConfig,
    LoadedConfig,
    ObservabilityConfig,
    SearchConfig,
    WebuiConfig,
)
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_loop_watchdog import FakeLoopWatchdog
from tests.fakes.adapters.driven.fake_notifier import FakeNotifier
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_shutdown_request_store import FakeShutdownRequestStore
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.fake_amule_api import FakeAmuleApi

AMULED = ClientName("amuled")
NODE_ID = NodeId("n1")
_MATCHER = Path(__file__).resolve().parents[5] / "deploy" / "matcher.yml"
_TARGETS = Path(__file__).resolve().parents[2] / "fixtures" / "golden_targets.yaml"
HEALTH = HealthConfig(
    client_status_interval=timedelta(minutes=1), no_progress_alert_after=timedelta(minutes=15)
)
# Off the minute, so that no retry lands on a status reading's or a stall watch's instant.
_BACKOFF = BackoffConfig(base_seconds=50.0, cap_seconds=600.0, factor=2.0, jitter_ratio=0.0)


class Loggers:
    """The loggers' factory a composer receives: one ``FakeLogger`` per name, kept for the test."""

    def __init__(self) -> None:
        self._by_name: dict[str, FakeLogger] = {}

    def __call__(self, name: str) -> FakeLogger:
        return self._by_name.setdefault(name, FakeLogger())

    def lines(self, name: str) -> list[LoggedLine]:
        """The lines of the logger named ``name``, such as ``NodeHealth.__module__``."""
        return self(name).lines


async def never_relaunched() -> None:
    """The webui's relaunch, which its watch never calls: the webui's thread runs."""


def _unread_step(name: str) -> None:
    """The loop watchdog's arming and disarming, which these tests do not read."""


async def supervise(composer: CrawlComposer, *, client: AmuleApiClient) -> None:
    """Has ``composer``'s supervisor take its jobs' iterations until the shutdown, ``client``
    entered as the run enters it."""
    async with client:
        await composer.supervisor.supervise()


async def run_lifecycle(composer: CrawlComposer, *, client: AmuleApiClient) -> None:
    """Runs ``composer``'s lifecycle until the shutdown, then its last sends, ``client`` entered."""
    async with client:
        await composer.lifecycle.run()


def amule_api_client(
    api: FakeAmuleApi, *, wall_clock: WallClock, request_bound_seconds: float = 60.0
) -> AmuleApiClient:
    """A client named ``amuled``, its requests answered by ``api`` on its clock, not entered."""
    search_start_store = FakeSearchStartStore()
    return AmuleApiClient(
        "amuled.test",
        client_name=AMULED,
        port=4711,
        password=api.password,
        timeout_seconds=10.0,
        request_bound_seconds=request_bound_seconds,
        page_size=500,
        progress_poll_interval=timedelta(seconds=5),
        transport_factory=api.transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=wall_clock,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )


def loaded_config(
    *,
    keywords: Sequence[str] = (),
    download: DownloadConfig | None = None,
    health: HealthConfig = HEALTH,
    notification_timeout_seconds: float = 5.0,
) -> LoadedConfig:
    """The node's config files: ``keywords`` searched, downloading where ``download`` is given, the
    shipped matcher's policy on the golden corpus's targets."""
    targets = read_targets(_TARGETS)
    return LoadedConfig(
        crawler_config=CrawlerConfig(
            search=SearchConfig(keywords=tuple(keywords), backoff=_BACKOFF),
            shutdown_deadline_seconds=10.0,
            amule_api_password="unread: the client is built apart",
            catalog_db_path="unread: the connection is opened apart",
            local_db_path="unread: the connection is opened apart",
            observability=ObservabilityConfig(
                log_level="INFO",
                notification_timeout_seconds=notification_timeout_seconds,
                notifications=(),
            ),
            download=download,
            webui=WebuiConfig(amule_url="http://amuled.test", source_period_gap=timedelta(hours=1)),
            health=health,
        ),
        targets=targets,
        matcher_config=read_matcher_config(_MATCHER),
    )


def build_crawl_composer(
    loop: asyncio.AbstractEventLoop,
    *,
    catalog: sqlite3.Connection,
    local: sqlite3.Connection,
    amule_client: AmuleApiClient,
    config: LoadedConfig | None = None,
    loggers: Loggers | None = None,
    notifier: Notifier | None = None,
    last_sends_notifier: Notifier | None = None,
    open_alert_store: InMemoryOpenAlertStore | None = None,
    shutdown_request: FakeShutdownRequestStore | None = None,
) -> CrawlComposer:
    """The crawl over ``amule_client`` on ``loop``'s clocks, sending through ``notifier``, a
    ``FakeNotifier`` of one destination per audience by default, its last sends through another."""
    config = config or loaded_config()
    return CrawlComposer(
        config,
        client_name=AMULED,
        catalog=catalog,
        local=local,
        amule_client=amule_client,
        webui_thread_alive=lambda: True,
        relaunch_webui=never_relaunched,
        node_id=NODE_ID,
        wall_clock=FakeLoopWallClock(loop),
        monotonic_clock=FakeLoopMonotonicClock(loop),
        waker=FakeWaker(),
        logger_factory=loggers or Loggers(),
        jitter_generator=FakeJitterGenerator(),
        engine=MatchingEngine(
            config.matcher_config, targets=config.targets, max_filename_length=4096
        ),
        status_reading_writer=InMemoryStatusReadingStore((AMULED,)),
        node_metric_writer=InMemoryNodeMetricStore(),
        open_alert_writer=open_alert_store or InMemoryOpenAlertStore(),
        shutdown_request_reader=shutdown_request or FakeShutdownRequestStore(),
        loop_watchdog=FakeLoopWatchdog(on_step=_unread_step),
        notifier=notifier or FakeNotifier(),
        last_sends_notifier=last_sends_notifier or FakeNotifier(),
    )
