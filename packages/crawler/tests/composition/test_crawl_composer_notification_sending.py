"""The notifier's jobs as the crawl's composer builds them: one per destination, one send's timeout
and the margin their time limit; a destination that never answers holds none of another's sends,
and one meeting a bug at every send alerts on its own job alone. Its lifecycle runs them on the
virtual-time loop, from the node's own events to its last sends."""

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.ports.driven.notifier import Notifier
from p2pwatch.composition.crawl_composer import CrawlComposer
from p2pwatch.domain.observability.events import JobBugsAlert
from p2pwatch.domain.observability.notification import RelayedLogLine, TierRise
from p2pwatch.domain.observability.notification_destination import Audience
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_notifier import ONE_DESTINATION_PER_AUDIENCE, FakeNotifier
from tests.fakes.adapters.driven.fake_raising_notifier import FakeRaisingNotifier
from tests.fakes.fake_amule_api import FakeAmuleApi, error
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    local_scope,
)
from tests.support.composition.crawl_composer import (
    NODE_ID,
    amule_api_client,
    build_crawl_composer,
    loaded_config,
    run_lifecycle,
)
from tests.support.virtual_time import VirtualLoop, running_virtual_loop

_COMMUNITY, _OPERATIONS = ONE_DESTINATION_PER_AUDIENCE
_CONNECTED = {"state": "connected", "high_id": True, "firewalled_tcp": False}
# A search's answer the shipped matcher rates at `notify` on 062A: a tier rise for the community.
_NOTIFY_RESULT = {
    "hash": "0123456789abcdef0123456789abcdef",
    "name": "KERORO Les demoiselles cambrioleuses.avi",
    "size_bytes": 367_001_600,
    "sources": {"total": 3},
}


@pytest.fixture
def connections(tmp_path: Path) -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection]]:
    with (
        catalog_scope(tmp_path / "catalog.db") as catalog,
        local_scope(tmp_path / "local.db") as local,
    ):
        yield catalog, local


class _Node:
    """A crawl's composer over a client of ``api`` on ``loop``, sending through ``notifier``, its
    last sends through ``last_sends_notifier``."""

    def __init__(
        self,
        loop: VirtualLoop,
        *,
        api: FakeAmuleApi,
        connections: tuple[sqlite3.Connection, sqlite3.Connection],
        notifier: Notifier,
        last_sends_notifier: Notifier,
        notification_timeout_seconds: float = 5.0,
    ) -> None:
        catalog, local = connections
        self.loop = loop
        self.open_alerts = InMemoryOpenAlertStore()
        self.shutdown_request = AsyncioShutdownRequestStore()
        self.client = amule_api_client(api, wall_clock=FakeLoopWallClock(loop))
        self.composer: CrawlComposer = build_crawl_composer(
            loop,
            catalog=catalog,
            local=local,
            amule_client=self.client,
            config=loaded_config(
                keywords=["keroro"], notification_timeout_seconds=notification_timeout_seconds
            ),
            notifier=notifier,
            last_sends_notifier=last_sends_notifier,
            open_alert_store=self.open_alerts,
            shutdown_request=self.shutdown_request,
        )

    async def run_for(self, duration: timedelta) -> None:
        """Runs the composer's lifecycle until the shutdown, ``duration`` from now."""
        self.loop.call_later(duration.total_seconds(), self.shutdown_request.set_shutdown_requested)
        await run_lifecycle(self.composer, client=self.client)


def _api(loop: VirtualLoop, *, results: list[dict[str, object]] | None = None) -> FakeAmuleApi:
    """An amuled whose channels are both connected, answering ``results`` to each search."""
    status = {"ec_connected": True, "ed2k": _CONNECTED, "kad": _CONNECTED}
    return FakeAmuleApi(
        monotonic_clock=FakeLoopMonotonicClock(loop), status=status, results=results
    )


def _unreachable(_request: httpx.Request) -> httpx.Response:
    return error(503, code="daemon_unreachable")


def _status_unreachable(api: FakeAmuleApi) -> None:
    """amuled unreachable from now on, its session kept."""
    api.overrides[("GET", "/api/v1/status")] = _unreachable


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_each_destination_s_sending_is_a_job_of_its_own_one_send_s_timeout_and_the_margin(
    *, connections: tuple[sqlite3.Connection, sqlite3.Connection]
) -> None:
    loop = running_virtual_loop()
    notifier = FakeNotifier()
    node = _Node(
        loop,
        api=_api(loop),
        connections=connections,
        notifier=notifier,
        last_sends_notifier=FakeNotifier(),
    )

    sending = [
        (str(supervised.job), supervised.time_limit)
        for supervised in node.composer.jobs
        if str(supervised.job).startswith("notification sending ")
    ]
    assert sending == [
        (f"notification sending {destination}", timedelta(minutes=5, seconds=5))
        for destination in ONE_DESTINATION_PER_AUDIENCE
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_destination_never_answering_holds_none_of_another_destination_s_sends(
    *, connections: tuple[sqlite3.Connection, sqlite3.Connection]
) -> None:
    loop = running_virtual_loop()
    # The tier rise first, held for good; then amuled unreachable, alerted to the operations.
    api = _api(loop, results=[_NOTIFY_RESULT])
    loop.call_later(10.0, _status_unreachable, api)
    notifier, last_sends = FakeNotifier(hanging=[_COMMUNITY]), FakeNotifier()
    node = _Node(
        loop,
        api=api,
        connections=connections,
        notifier=notifier,
        last_sends_notifier=last_sends,
        notification_timeout_seconds=3600.0,
    )

    await node.run_for(timedelta(minutes=5))

    assert [
        (audience, notification.message)
        for audience, notification in notifier.calls
        if isinstance(notification, RelayedLogLine)
    ] == [
        (Audience.OPERATIONS, "🟢 node online (download off)"),
        (Audience.OPERATIONS, "Reevaluation: 0 files evaluated, 0 decisions changed"),
        (Audience.OPERATIONS, "amuled unreachable for 2 min"),
    ]
    assert len(notifier.calls) == 3
    assert [(audience, type(notification)) for audience, notification in last_sends.calls] == [
        (Audience.COMMUNITY, TierRise)
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_one_destination_meeting_a_bug_at_every_send_alerts_on_its_own_job_alone(
    *, connections: tuple[sqlite3.Connection, sqlite3.Connection]
) -> None:
    loop = running_virtual_loop()
    # amuled unreachable: the operations hear of the start, then of each alert; the community never.
    api = _api(loop)
    api.overrides[("POST", "/api/v1/auth/login")] = _unreachable
    raising = FakeRaisingNotifier(RuntimeError("an embed apprise cannot build"))
    node = _Node(
        loop,
        api=api,
        connections=connections,
        notifier=raising,
        last_sends_notifier=FakeNotifier(),
    )

    await node.run_for(timedelta(minutes=20))

    bugs = [
        open_alert.alert.when_failing
        for open_alert in node.open_alerts.read_open_alerts()
        if isinstance(open_alert.alert.when_failing, JobBugsAlert)
    ]
    assert bugs == [
        JobBugsAlert(job_name="notification sending fake operations", in_a_row=3, node_id=NODE_ID)
    ]
