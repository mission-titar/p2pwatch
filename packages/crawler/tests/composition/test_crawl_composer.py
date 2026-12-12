"""The crawl's composer: its jobs, in the order the supervisor starts them, those over its aMule
client sending their requests to it, their checks recorded on its dependencies. The supervisor it
builds runs their iterations on the virtual-time loop, so that they share one simulated time."""

import json
import logging
import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import pytest_asyncio

from p2pwatch.adapters.driven.amule_api.amule_api_client import REQUESTS_PER_CALL
from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.composition.job_time_limits import TIME_LIMIT_MARGIN
from p2pwatch.domain.crawler_config import DownloadConfig, HealthConfig
from p2pwatch.domain.health.health_rule import HealthRule
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import Channel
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
from p2pwatch.domain.status_reading import CHANNEL_NOT_CONNECTED, SEARCHES_FAILED
from p2pwatch.domain.watched_activity import WatchedActivity, WatchedCrawl, WatchedDownloads
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.fake_amule_api import FakeAmuleApi, error
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    local_scope,
)
from tests.support.composition.crawl_composer import (
    AMULED,
    HEALTH,
    NODE_ID,
    amule_api_client,
    build_crawl_composer,
    loaded_config,
    supervise,
)
from tests.support.virtual_time import MONOTONIC_EPOCH, VirtualLoop, running_virtual_loop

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
_LOGIN = ("POST", "/api/v1/auth/login")
_SEARCH = ("POST", "/api/v1/search")
_CONNECTED = {"state": "connected", "high_id": True, "firewalled_tcp": False}
_SHORT_HEALTH = HealthConfig(
    client_status_interval=timedelta(seconds=2), no_progress_alert_after=timedelta(minutes=2)
)
_KAD = Channel("kad")
_ED2K_CRAWL = WatchedCrawl(client_name=AMULED, channel=Channel("ed2k"))
_KAD_CRAWL = WatchedCrawl(client_name=AMULED, channel=_KAD)
_DOWNLOADS = WatchedDownloads(client_name=AMULED)
_A_MINUTE = timedelta(minutes=1)
# Between two readings and two download rounds; the searches, backed off, retry at 22 min 30 s.
_ANSWERING_AGAIN_AT = timedelta(minutes=15, seconds=40)


def _unreachable(*, for_seconds: float) -> ClientUnreachableAlert:
    return ClientUnreachableAlert(
        client_name=AMULED, unreachable_for_seconds=for_seconds, node_id=NODE_ID
    )


def _stalled(activity: WatchedActivity, *, for_seconds: float) -> ProgressStalledAlert:
    return ProgressStalledAlert(activity=activity, stalled_for_seconds=for_seconds, node_id=NODE_ID)


def _moving_again(activity: WatchedActivity) -> ProgressStalledAlertEnded:
    return ProgressStalledAlertEnded(activity=activity, node_id=NODE_ID)


def _unreachable_login(_request: httpx.Request) -> httpx.Response:
    return error(503, code="daemon_unreachable")


@pytest.fixture
def catalog_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with catalog_scope(tmp_path / "catalog.db") as connection:
        yield connection


@pytest.fixture
def local_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with local_scope(tmp_path / "local.db") as connection:
        yield connection


class _AlertLooks:
    """Reads the open alerts' store at each look: each alert opened since the look before, then
    each ended, stamped with the look's index."""

    def __init__(self, store: InMemoryOpenAlertStore) -> None:
        self._store = store
        self._open: tuple[OpenAlert, ...] = ()
        self._looks = 0
        self.changes: list[tuple[int, Event]] = []

    def look(self) -> None:
        index = self._looks
        now = self._store.read_open_alerts()
        alerts_now, alerts_before = {o.alert for o in now}, {o.alert for o in self._open}
        self.changes += [(index, o.alert.when_failing) for o in now if o.alert not in alerts_before]
        self.changes += [
            (index, o.alert.when_healthy_again) for o in self._open if o.alert not in alerts_now
        ]
        self._open = now
        self._looks += 1


class _Node:
    """A crawl's composer over a client of ``api`` on ``loop``, and the doubles its tests read."""

    def __init__(
        self,
        loop: VirtualLoop,
        *,
        api: FakeAmuleApi,
        tmp_path: Path,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        downloading: bool,
        health: HealthConfig = HEALTH,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        self.loop = loop
        self.api = api
        self._caplog = caplog
        self.open_alerts = InMemoryOpenAlertStore()
        self.shutdown_request = AsyncioShutdownRequestStore()
        self.client = amule_api_client(api, wall_clock=FakeLoopWallClock(loop))
        download = _download_config(tmp_path) if downloading else None
        self.composer = build_crawl_composer(
            loop,
            catalog=catalog,
            local=local,
            amule_client=self.client,
            config=loaded_config(keywords=_KEYWORDS, download=download, health=health),
            open_alert_store=self.open_alerts,
            shutdown_request=self.shutdown_request,
        )

    async def supervise_for(self, duration: timedelta) -> None:
        """Has the composer's supervisor take its jobs' iterations until the shutdown, ``duration``
        from now."""
        self.loop.call_later(duration.total_seconds(), self.shutdown_request.set_shutdown_requested)
        await supervise(self.composer, client=self.client)

    async def alert_changes(self, *, looks: int, every: timedelta) -> list[tuple[timedelta, Event]]:
        """Each alert opened or ended, by the time it did to ``every``, over ``looks`` of them
        ``every`` apart, each half of it past its time."""
        alert_looks = _AlertLooks(self.open_alerts)
        for index in range(looks):
            self.loop.call_later((index + 0.5) * every.total_seconds(), alert_looks.look)
        await self.supervise_for(looks * every)
        return [(index * every, event) for index, event in alert_looks.changes]

    async def alerts_minute_by_minute(self, *, minutes: int) -> list[tuple[int, Event]]:
        """Each alert opened or ended, by the minute since the start it did, over ``minutes``."""
        changes = await self.alert_changes(looks=minutes, every=_A_MINUTE)
        return [(elapsed // _A_MINUTE, event) for elapsed, event in changes]

    def answer_again_at(self, instant: timedelta) -> None:
        """amuled, unreachable until ``instant``, logs the client in from there on."""
        self.loop.call_later(instant.total_seconds(), self.api.overrides.pop, _LOGIN)

    def dependencies_changed_under(self, rule: HealthRule) -> list[str]:
        """The dependency of each change of health its jobs recorded under ``rule``, as the log
        names it: "channel amuled kad"."""
        changes = [
            record.getMessage()
            for record in self._caplog.records
            if record.name == NodeHealth.__module__
        ]
        return [change.split(", ")[0] for change in changes if f", {rule.name}: " in change]


def _download_config(tmp_path: Path) -> DownloadConfig:
    # Off the minute, so that no round lands on a stall watch's look.
    return DownloadConfig(
        poll_interval_seconds=25.0,
        min_free_bytes=_FLOOR_NO_DISK_REACHES,
        lost_after=timedelta(days=1),
        output_directory=str(tmp_path),
        reappeared_after=timedelta(hours=12),
        sources_interval=timedelta(minutes=5),
    )


class _NodeFactory:
    """Builds a test's node and the amuled it drives, both on the virtual loop's clock."""

    def __init__(
        self,
        loop: VirtualLoop,
        *,
        tmp_path: Path,
        catalog: sqlite3.Connection,
        local: sqlite3.Connection,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        self.loop = loop
        self._tmp_path = tmp_path
        self._catalog = catalog
        self._local = local
        self._caplog = caplog

    def api(self, **answers: Any) -> FakeAmuleApi:
        """An amuled answering on the loop's clock, ``answers`` as ``FakeAmuleApi`` takes them."""
        return FakeAmuleApi(monotonic_clock=FakeLoopMonotonicClock(self.loop), **answers)

    def __call__(
        self, api: FakeAmuleApi, *, downloading: bool, health: HealthConfig = HEALTH
    ) -> _Node:
        return _Node(
            self.loop,
            api=api,
            tmp_path=self._tmp_path,
            catalog=self._catalog,
            local=self._local,
            downloading=downloading,
            health=health,
            caplog=self._caplog,
        )


@pytest_asyncio.fixture
async def node_on(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
    caplog: pytest.LogCaptureFixture,
) -> _NodeFactory:
    caplog.set_level(logging.DEBUG, logger=NodeHealth.__module__)
    return _NodeFactory(
        running_virtual_loop(),
        tmp_path=tmp_path,
        catalog=catalog_connection,
        local=local_connection,
        caplog=caplog,
    )


def _seconds(instant: MonotonicInstant) -> float:
    return (instant - MONOTONIC_EPOCH).total_seconds()


@pytest.mark.parametrize("downloading", [True, False], ids=["downloading", "not-downloading"])
@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_jobs_over_a_client_track_its_downloads_on_a_node_that_downloads_alone(
    node_on: _NodeFactory, *, downloading: bool
) -> None:
    node = node_on(node_on.api(), downloading=downloading)

    tracking = _TRACKING if downloading else []
    assert [str(supervised.job) for supervised in node.composer.jobs] == [
        "webui thread watch",
        "status reading amuled",
        *tracking,
        *_SEARCHES,
        "stall watch amuled",
        *_SENDING,
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_download_and_source_tracking_are_each_cut_at_the_tracking_s_time_limit(
    node_on: _NodeFactory,
) -> None:
    node = node_on(node_on.api(), downloading=True)

    limits = [(str(supervised.job), supervised.time_limit) for supervised in node.composer.jobs]
    # The client's two lists, each call its requests of 60 s, then the margin.
    two_calls = 2 * REQUESTS_PER_CALL * timedelta(seconds=60) + TIME_LIMIT_MARGIN
    assert [(name, limit) for name, limit in limits if name in _TRACKING] == [
        ("download tracking amuled", two_calls),
        ("source tracking amuled", two_calls),
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_status_reading_the_tracking_and_each_search_send_their_requests_to_the_client(
    node_on: _NodeFactory,
) -> None:
    api = node_on.api()
    node = node_on(api, downloading=True)

    await node.supervise_for(timedelta(seconds=90))

    paths = {request.url.path for request in api.requests}
    starts = [
        json.loads(request.content)
        for request in api.requests
        if (request.method, request.url.path) == _SEARCH
    ]
    assert {"/api/v1/status", "/api/v1/downloads"} <= paths
    assert sorted({(start["type"], start["query"]) for start in starts}) == [
        (search_type, keyword) for search_type in ("global", "kad") for keyword in _KEYWORDS
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_status_reading_records_a_channel_on_the_dependency_its_searches_record_on(
    node_on: _NodeFactory,
) -> None:
    # aMule's status by default: neither channel connected.
    api = node_on.api(refused_search_types=frozenset({"kad"}))
    node = node_on(api, downloading=False)

    await node.supervise_for(timedelta(minutes=10))

    assert node.dependencies_changed_under(SEARCHES_FAILED) == ["channel amuled kad"]
    assert "channel amuled kad" in node.dependencies_changed_under(CHANNEL_NOT_CONNECTED)


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_kad_without_contact_alerts_off_its_network_its_searches_answered_empty_stalling_not(
    node_on: _NodeFactory,
) -> None:
    # amuled accepts a Kad search while Kad has no contact, and ends it empty.
    api = node_on.api(
        status={"ec_connected": True, "ed2k": _CONNECTED, "kad": {"state": "connecting"}}
    )
    node = node_on(api, downloading=False)

    assert await node.alerts_minute_by_minute(minutes=20) == [
        (
            5,
            ChannelNotConnectedAlert(
                client_name=AMULED, channel=_KAD, not_connected_for_seconds=300.0, node_id=NODE_ID
            ),
        )
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_amuled_unreachable_alerts_at_2_min_and_stalls_each_channel_at_15_until_it_answers(
    node_on: _NodeFactory,
) -> None:
    api = node_on.api(status={"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED})
    api.overrides[_LOGIN] = _unreachable_login
    node = node_on(api, downloading=False)
    node.answer_again_at(_ANSWERING_AGAIN_AT)

    assert await node.alerts_minute_by_minute(minutes=24) == [
        (2, _unreachable(for_seconds=120.0)),
        (15, _stalled(_ED2K_CRAWL, for_seconds=900.0)),
        (15, _stalled(_KAD_CRAWL, for_seconds=900.0)),
        (18, ClientUnreachableAlertEnded(client_name=AMULED, node_id=NODE_ID)),
        (23, _moving_again(_ED2K_CRAWL)),
        (23, _moving_again(_KAD_CRAWL)),
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_amuled_read_every_2_s_alerts_unreachable_at_4_s_its_channels_stalling_at_2_min(
    node_on: _NodeFactory,
) -> None:
    api = node_on.api(status={"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED})
    api.overrides[_LOGIN] = _unreachable_login
    node = node_on(api, downloading=False, health=_SHORT_HEALTH)

    alerts = await node.alert_changes(looks=61, every=timedelta(seconds=2))

    assert alerts == [
        (timedelta(seconds=4), _unreachable(for_seconds=4.0)),
        (timedelta(minutes=2), _stalled(_ED2K_CRAWL, for_seconds=120.0)),
        (timedelta(minutes=2), _stalled(_KAD_CRAWL, for_seconds=120.0)),
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_status_reading_and_the_stall_watch_wait_the_node_s_status_interval(
    node_on: _NodeFactory,
) -> None:
    api = node_on.api(refused_search_types=frozenset({"global", "kad"}))  # no search progresses
    # Off any minute: a watch looking every minute would see its stall at 2 min only.
    health = HealthConfig(
        client_status_interval=timedelta(seconds=2), no_progress_alert_after=timedelta(seconds=101)
    )
    node = node_on(api, downloading=False, health=health)

    alerts = await node.alert_changes(looks=55, every=timedelta(seconds=2))

    reads = [_seconds(at) for at, request in api.calls if request.url.path == "/api/v1/status"]
    assert reads[:4] == [0.0, 2.0, 4.0, 6.0]
    stalls = [(at, event) for at, event in alerts if isinstance(event, ProgressStalledAlert)]
    assert stalls == [
        (timedelta(seconds=102), _stalled(_ED2K_CRAWL, for_seconds=101.0)),
        (timedelta(seconds=102), _stalled(_KAD_CRAWL, for_seconds=101.0)),
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_on_a_node_that_downloads_amuled_unreachable_stalls_its_downloads_too(
    node_on: _NodeFactory,
) -> None:
    api = node_on.api(status={"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED})
    api.overrides[_LOGIN] = _unreachable_login
    node = node_on(api, downloading=True)
    node.answer_again_at(_ANSWERING_AGAIN_AT)

    # The disk under this node's floor is an outage of its own: the downloads' round is done.
    disk_low = DiskSpaceLowAlert(
        client_name=AMULED, min_free_bytes=_FLOOR_NO_DISK_REACHES, node_id=NODE_ID
    )
    assert await node.alerts_minute_by_minute(minutes=24) == [
        (2, _unreachable(for_seconds=120.0)),
        (15, _stalled(_ED2K_CRAWL, for_seconds=900.0)),
        (15, _stalled(_KAD_CRAWL, for_seconds=900.0)),
        (15, _stalled(_DOWNLOADS, for_seconds=900.0)),
        (16, disk_low),
        (16, _moving_again(_DOWNLOADS)),
        (18, ClientUnreachableAlertEnded(client_name=AMULED, node_id=NODE_ID)),
        (23, _moving_again(_ED2K_CRAWL)),
        (23, _moving_again(_KAD_CRAWL)),
    ]
