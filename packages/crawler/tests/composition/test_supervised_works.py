"""The works the supervisor runs as the node builds them, in the order it starts them: the turns of
those over its aMule client sent to that client, their checks recorded on its parts."""

import sqlite3
from collections.abc import Iterator
from contextlib import suppress
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import CHANNELS, AmuleApiClient
from p2pwatch.adapters.driven.config.crawler_config import read_matcher_config, read_targets
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_decision_store import SqliteDecisionStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_observation_store import (
    SqliteObservationStore,
)
from p2pwatch.application.steps.backoff_registry import BackoffPolicy, BackoffRegistry
from p2pwatch.application.steps.file_judge import FileJudge
from p2pwatch.application.steps.notification_outbox import NotificationOutbox
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.supervised_works import supervised_works
from p2pwatch.composition.work_time_limits import AmuleWorkTimeLimits
from p2pwatch.domain.crawler_config import DownloadConfig, HealthConfig
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.health.health_rule import HealthRule
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.observability.events import (
    ChannelNotConnectedAlert,
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
    DiskSpaceLowAlert,
    Event,
    ProgressStalledAlert,
    ProgressStalledAlertEnded,
)
from p2pwatch.domain.observability.notification_sends import notification_service_dependencies
from p2pwatch.domain.status_reading import CHANNEL_NOT_CONNECTED, SEARCHES_FAILED
from p2pwatch.domain.watched_function import WatchedCrawl, WatchedDownloads, WatchedFunction
from tests.fakes.adapters.driven.fake_backoff_state_store import FakeBackoffStateStore
from tests.fakes.adapters.driven.fake_jitter_generator import FakeJitterGenerator
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_notifier import ONE_SERVICE_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_waker import FakeWaker
from tests.fakes.application.steps.fake_event_dispatch import FakeEventDispatch
from tests.fakes.fake_amule_api import FakeAmuleApi, error
from tests.support.adapters.driven.amule_api.entered_clients import EnterClient
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_opener import (
    open_catalog,
    open_local,
)
from tests.support.application.steps.node_health import build_node_health
from tests.support.composition.supervised_works import never_relaunched

pytestmark = pytest.mark.asyncio

_AMULED = ClientName("amuled")
_NODE_ID = NodeId("n1")
_MATCHER = Path(__file__).resolve().parents[4] / "deploy" / "matcher.yml"
_TARGETS = Path(__file__).resolve().parents[1] / "fixtures" / "golden_targets.yaml"
_KEYWORDS = ["keroro", "titar"]
_TRACKING = ["download tracking amuled", "source tracking amuled"]
_SEARCHES = [
    "search 'keroro' amuled ed2k",
    "search 'titar' amuled ed2k",
    "search 'keroro' amuled kad",
    "search 'titar' amuled kad",
]
_SENDING = ["notification sending fake community", "notification sending fake operations"]
# A floor no disk reaches: each reading of the free space is under it.
_FLOOR_NO_DISK_REACHES = 2**62
_START = MonotonicInstant(nanoseconds=0)  # where ``FakeTime``'s monotonic clock starts
_LOGIN = ("POST", "/api/v1/auth/login")
_CONNECTED = {"state": "connected", "high_id": True, "firewalled_tcp": False}
_DEFAULT_HEALTH = HealthConfig(
    client_status_interval=timedelta(minutes=1), no_progress_alert_after=timedelta(minutes=15)
)
_SHORT_HEALTH = HealthConfig(
    client_status_interval=timedelta(seconds=2), no_progress_alert_after=timedelta(minutes=2)
)
_KAD = Channel("kad")
_ED2K_CRAWL = WatchedCrawl(client_name=_AMULED, channel=Channel("ed2k"))
_KAD_CRAWL = WatchedCrawl(client_name=_AMULED, channel=_KAD)
_DOWNLOADS = WatchedDownloads(client_name=_AMULED)
_TIME_LIMITS = AmuleWorkTimeLimits(
    request_bound=timedelta(seconds=60),
    search_budget=timedelta(seconds=120),
    keywords=[Keyword(keyword) for keyword in _KEYWORDS],
)


def _unreachable(*, for_seconds: float) -> ClientUnreachableAlert:
    return ClientUnreachableAlert(
        client_name=_AMULED, unreachable_for_seconds=for_seconds, node_id=_NODE_ID
    )


def _stalled(function: WatchedFunction, *, for_seconds: float) -> ProgressStalledAlert:
    return ProgressStalledAlert(
        function=function, stalled_for_seconds=for_seconds, node_id=_NODE_ID
    )


def _moving_again(function: WatchedFunction) -> ProgressStalledAlertEnded:
    return ProgressStalledAlertEnded(function=function, node_id=_NODE_ID)


@pytest.fixture
def catalog_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_catalog(tmp_path / "catalog.db")
    yield connection
    connection.close()


@pytest.fixture
def local_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_local(tmp_path / "local.db")
    yield connection
    connection.close()


class _Node:
    """The parts a node builds once, and the log of every change of health its works record."""

    def __init__(
        self,
        *,
        tmp_path: Path,
        catalog_connection: sqlite3.Connection,
        local_connection: sqlite3.Connection,
        enter: EnterClient,
    ) -> None:
        self.time = FakeTime()
        self.dispatch = FakeEventDispatch()
        self.alert_dispatch = FakeEventDispatch()
        self.health_logger = FakeLogger()
        self.node_health = build_node_health(
            dispatch=self.alert_dispatch, logger=self.health_logger
        )
        self.observation_store = SqliteObservationStore(catalog_connection)
        self.decision_store = SqliteDecisionStore(catalog_connection)
        self.backoff_state_store = FakeBackoffStateStore()
        self.backoff = BackoffRegistry(
            BackoffPolicy(base_seconds=60.0, cap_seconds=600.0, factor=2.0, jitter_ratio=0.0),
            wall_clock=self.time.wall,
            monotonic_clock=self.time.monotonic,
            jitter_generator=FakeJitterGenerator(),
            backoff_state_reader=self.backoff_state_store,
        )
        self.tmp_path = tmp_path
        self.catalog_connection = catalog_connection
        self.local_connection = local_connection
        self._enter = enter

    def works(
        self,
        client: AmuleApiClient,
        *,
        downloading: bool,
        health: HealthConfig = _DEFAULT_HEALTH,
    ) -> list[SupervisedWork]:
        """The works over ``client`` as the composition builds them, downloading or not."""
        return supervised_works(
            webui_thread_alive=lambda: True,
            relaunch_webui=never_relaunched,
            amule_client=client,
            client_name=_AMULED,
            channels=CHANNELS,
            keywords=_KEYWORDS,
            download_config=self._download_config() if downloading else None,
            targets=read_targets(_TARGETS),
            catalog_connection=self.catalog_connection,
            local_connection=self.local_connection,
            observation_store=self.observation_store,
            decision_store=self.decision_store,
            backoff=self.backoff,
            backoff_state_writer=self.backoff_state_store,
            file_judge=self._file_judge(),
            status_reading_writer=InMemoryStatusReadingStore((_AMULED,)),
            node_health=self.node_health,
            dispatch=self.dispatch,
            outbox=NotificationOutbox(waker=FakeWaker()),
            notifier=FakeNotifier(),
            service_dependencies=notification_service_dependencies(
                ONE_SERVICE_PER_AUDIENCE, node_id=_NODE_ID
            ),
            notification_timeout_seconds=5.0,
            waker=FakeWaker(),
            wall_clock=self.time.wall,
            monotonic_clock=self.time.monotonic,
            time_limits=_TIME_LIMITS,
            health=health,
            node_id=_NODE_ID,
        )

    async def client(self, api: FakeAmuleApi) -> AmuleApiClient:
        """A client of the node's aMule, its requests answered by ``api``, entered."""
        search_start_store = FakeSearchStartStore()
        client = AmuleApiClient(
            "amuled.test",
            client_name=_AMULED,
            port=4711,
            password=api.password,
            timeout_seconds=10.0,
            request_bound_seconds=60.0,
            page_size=500,
            progress_poll_interval=timedelta(seconds=5),
            transport_factory=api.transport,
            monotonic_clock=api.monotonic_clock,
            wall_clock=self.time.wall,
            search_start_writer=search_start_store,
            search_start_reader=search_start_store,
        )
        return await self._enter(client)

    def _download_config(self) -> DownloadConfig:
        return DownloadConfig(
            poll_interval_seconds=30.0,
            min_free_bytes=_FLOOR_NO_DISK_REACHES,
            lost_after=timedelta(days=1),
            output_directory=str(self.tmp_path),
            reappeared_after=timedelta(hours=12),
            sources_interval=timedelta(minutes=5),
        )

    def _file_judge(self) -> FileJudge:
        return FileJudge(
            observation_reader=self.observation_store,
            decision_writer=self.decision_store,
            decision_reader=self.decision_store,
            engine=MatchingEngine(
                read_matcher_config(_MATCHER),
                targets=read_targets(_TARGETS),
                max_filename_length=4096,
            ),
            waker=FakeWaker(),
            dispatch=self.dispatch,
            wall_clock=self.time.wall,
            node_id=_NODE_ID,
        )

    async def alerts_turn_by_turn(
        self, works: list[SupervisedWork], *, turns: int, every: timedelta
    ) -> list[tuple[timedelta, Event]]:
        """Each alert's time since the start and event, over ``turns`` turns of every work,
        ``every`` apart, an expected error suppressed."""
        alerts: list[tuple[timedelta, Event]] = []
        for _ in range(turns):
            elapsed = self.time.monotonic.now() - _START
            dispatched = len(self.alert_dispatch.events)
            for supervised in works:
                with suppress(ExpectedError):
                    await supervised.work.run_once()
            alerts += [(elapsed, alert) for alert in self.alert_dispatch.events[dispatched:]]
            self.time.advance(every)
        return alerts

    async def alerts_minute_by_minute(
        self, works: list[SupervisedWork], *, minutes: int
    ) -> list[tuple[int, Event]]:
        """Each alert's minute since the start and event, over a turn of every work at each of
        ``minutes``."""
        a_minute = timedelta(minutes=1)
        alerts = await self.alerts_turn_by_turn(works, turns=minutes, every=a_minute)
        return [(elapsed // a_minute, alert) for elapsed, alert in alerts]

    def parts_changed_under(self, rule: HealthRule) -> list[str]:
        """The part of each change of health its works recorded under ``rule``, as the log names
        it: "channel amuled kad"."""
        changes = [line.message for line in self.health_logger.lines]
        return [change.split(", ")[0] for change in changes if f", {rule.name}: " in change]


@pytest.fixture
def node(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
    enter: EnterClient,
) -> _Node:
    return _Node(
        tmp_path=tmp_path,
        catalog_connection=catalog_connection,
        local_connection=local_connection,
        enter=enter,
    )


def _named(works: list[SupervisedWork], *, name: str) -> SupervisedWork:
    [work] = [supervised for supervised in works if str(supervised.work) == name]
    return work


async def test_the_works_over_a_client_send_their_requests_to_it_the_watches_and_sending_none(
    node: _Node,
) -> None:
    api = FakeAmuleApi()

    asked_the_client: list[tuple[str, bool]] = []
    for supervised in node.works(await node.client(api), downloading=True):
        requests_before = len(api.requests)
        await supervised.work.run_once()
        asked_the_client.append((str(supervised.work), len(api.requests) > requests_before))

    assert asked_the_client == [
        ("webui thread watch", False),
        ("status reading amuled", True),
        ("download tracking amuled", True),
        ("source tracking amuled", True),
        ("search 'keroro' amuled ed2k", True),
        ("search 'titar' amuled ed2k", True),
        ("search 'keroro' amuled kad", True),
        ("search 'titar' amuled kad", True),
        ("stall watch amuled", False),
        *((sending, False) for sending in _SENDING),
    ]


@pytest.mark.parametrize("downloading", [True, False], ids=["downloading", "not-downloading"])
async def test_the_works_over_a_client_track_its_downloads_on_a_node_that_downloads_alone(
    node: _Node, *, downloading: bool
) -> None:
    works = node.works(await node.client(FakeAmuleApi()), downloading=downloading)

    tracking = _TRACKING if downloading else []
    assert [str(supervised.work) for supervised in works] == [
        "webui thread watch",
        "status reading amuled",
        *tracking,
        *_SEARCHES,
        "stall watch amuled",
        *_SENDING,
    ]


async def test_the_download_and_source_tracking_are_each_cut_at_the_tracking_s_time_limit(
    node: _Node,
) -> None:
    works = node.works(await node.client(FakeAmuleApi()), downloading=True)

    limits = [(str(supervised.work), supervised.time_limit) for supervised in works]
    assert [(name, limit) for name, limit in limits if name in _TRACKING] == [
        ("download tracking amuled", _TIME_LIMITS.of_tracking()),
        ("source tracking amuled", _TIME_LIMITS.of_tracking()),
    ]


async def test_the_status_reading_records_a_channel_on_the_part_its_searches_record_on(
    node: _Node,
) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/search")] = lambda _request: error(
        400, code="amuled_rejected", message="Kad is not running"
    )
    works = node.works(await node.client(api), downloading=False)

    # Three searches on Kad refused, then aMule's status by default: neither channel connected.
    for keyword in ["keroro", "titar", "keroro"]:
        with suppress(ExpectedError):
            await _named(works, name=f"search '{keyword}' amuled kad").work.run_once()
    for _ in range(6):
        await _named(works, name="status reading amuled").work.run_once()

    assert node.parts_changed_under(SEARCHES_FAILED) == ["channel amuled kad"]
    assert "channel amuled kad" in node.parts_changed_under(CHANNEL_NOT_CONNECTED)


async def test_kad_without_contact_alerts_off_its_network_its_searches_answered_empty_stalling_not(
    node: _Node,
) -> None:
    # amuled accepts a Kad search while Kad has no contact, and ends it empty.
    api = FakeAmuleApi(
        status={"ec_connected": True, "ed2k": _CONNECTED, "kad": {"state": "connecting"}}
    )
    works = node.works(await node.client(api), downloading=False)

    assert await node.alerts_minute_by_minute(works, minutes=20) == [
        (
            5,
            ChannelNotConnectedAlert(
                client_name=_AMULED, channel=_KAD, not_connected_for_seconds=300.0, node_id=_NODE_ID
            ),
        )
    ]


async def test_amuled_unreachable_alerts_at_2_min_and_stalls_each_channel_at_15_until_it_answers(
    node: _Node,
) -> None:
    api = FakeAmuleApi(status={"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED})
    api.overrides[_LOGIN] = lambda _request: error(503, code="daemon_unreachable")
    works = node.works(await node.client(api), downloading=False)

    unreachable = await node.alerts_minute_by_minute(works, minutes=16)
    del api.overrides[_LOGIN]
    answering = await node.alerts_minute_by_minute(works, minutes=3)

    assert unreachable == [
        (2, _unreachable(for_seconds=120.0)),
        (15, _stalled(_ED2K_CRAWL, for_seconds=900.0)),
        (15, _stalled(_KAD_CRAWL, for_seconds=900.0)),
    ]
    assert answering == [
        (16, _moving_again(_ED2K_CRAWL)),
        (16, _moving_again(_KAD_CRAWL)),
        (18, ClientUnreachableAlertEnded(client_name=_AMULED, node_id=_NODE_ID)),
    ]


async def test_amuled_read_every_2_s_alerts_unreachable_at_4_s_its_channels_stalling_at_2_min(
    node: _Node,
) -> None:
    api = FakeAmuleApi(status={"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED})
    api.overrides[_LOGIN] = lambda _request: error(503, code="daemon_unreachable")
    works = node.works(await node.client(api), downloading=False, health=_SHORT_HEALTH)

    alerts = await node.alerts_turn_by_turn(works, turns=61, every=timedelta(seconds=2))

    assert alerts == [
        (timedelta(seconds=4), _unreachable(for_seconds=4.0)),
        (timedelta(minutes=2), _stalled(_ED2K_CRAWL, for_seconds=120.0)),
        (timedelta(minutes=2), _stalled(_KAD_CRAWL, for_seconds=120.0)),
    ]


async def test_the_status_reading_and_the_stall_watch_wait_the_node_s_status_interval(
    node: _Node,
) -> None:
    works = node.works(await node.client(FakeAmuleApi()), downloading=False, health=_SHORT_HEALTH)

    for name in ("status reading amuled", "stall watch amuled"):
        await _named(works, name=name).work.run_once()
        await _named(works, name=name).work.wait_for_next_turn()

    assert node.time.sleeps == [timedelta(seconds=2)] * 2


async def test_on_a_node_that_downloads_amuled_unreachable_stalls_its_downloads_too(
    node: _Node,
) -> None:
    api = FakeAmuleApi(status={"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED})
    api.overrides[_LOGIN] = lambda _request: error(503, code="daemon_unreachable")
    works = node.works(await node.client(api), downloading=True)

    unreachable = await node.alerts_minute_by_minute(works, minutes=16)
    del api.overrides[_LOGIN]
    answering = await node.alerts_minute_by_minute(works, minutes=1)

    assert unreachable == [
        (2, _unreachable(for_seconds=120.0)),
        (15, _stalled(_ED2K_CRAWL, for_seconds=900.0)),
        (15, _stalled(_KAD_CRAWL, for_seconds=900.0)),
        (15, _stalled(_DOWNLOADS, for_seconds=900.0)),
    ]
    # The disk under this node's floor is an outage of its own: the downloads' round is done.
    disk_low = DiskSpaceLowAlert(
        client_name=_AMULED, min_free_bytes=_FLOOR_NO_DISK_REACHES, node_id=_NODE_ID
    )
    assert answering == [
        (16, disk_low),
        (16, _moving_again(_ED2K_CRAWL)),
        (16, _moving_again(_KAD_CRAWL)),
        (16, _moving_again(_DOWNLOADS)),
    ]
