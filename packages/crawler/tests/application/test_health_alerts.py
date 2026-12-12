"""Every health alert's event and the reading it opens and ends at, from the status readings and
the free-space readings."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.application.steps.download_cycle import DownloadCycle
from p2pwatch.application.steps.status_watcher import StatusWatcher
from p2pwatch.domain.client_errors import ClientError
from p2pwatch.domain.identifiers import Channel, ClientName
from p2pwatch.domain.observability.events import (
    ChannelNotConnectedAlert,
    ChannelNotConnectedAlertEnded,
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
    DiskSpaceLowAlert,
    DiskSpaceLowAlertEnded,
    Event,
)
from p2pwatch.domain.status_reading import (
    ChannelStatus,
    ClientStatus,
    channel_dependency,
    client_dependency,
)
from tests.fakes.adapters.driven.fake_download_client import FakeDownloadClient
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_free_space_meter import FakeFreeSpaceMeter
from tests.fakes.adapters.driven.fake_search_client import make_unreachable
from tests.fakes.adapters.driven.fake_status_client import FakeStatusClient
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_tracked_download_store import FakeTrackedDownloadStore
from tests.support.application.steps.download_cycle import NODE_ID, build_cycle
from tests.support.application.steps.node_health import build_node_health

pytestmark = pytest.mark.asyncio

_AMULED = ClientName("amuled")
_ED2K, _KAD = _CHANNELS = (Channel("ed2k"), Channel("kad"))
_A_MINUTE = timedelta(minutes=1)
_GIB = 2**30
_FLOOR = 10 * _GIB

type _StatusReading = ClientStatus | ClientError


def _status(*, ed2k: tuple[bool, bool | None], kad: tuple[bool, bool | None]) -> ClientStatus:
    return ClientStatus(
        version="3.0.1",
        channels=(
            ChannelStatus(channel=Channel("ed2k"), connected=ed2k[0], connectable=ed2k[1]),
            ChannelStatus(channel=Channel("kad"), connected=kad[0], connectable=kad[1]),
        ),
    )


_UP = (True, True)
_OFF = (False, None)  # off its network, so aMule cannot tell whether it is connectable
_ALL_UP = _status(ed2k=_UP, kad=_UP)


class _Reading(ABC):
    """One reading the node takes, such as a status reading."""

    @abstractmethod
    async def take(self) -> None:
        """Runs the step that takes it."""


async def _alerts(
    readings: Sequence[_Reading], *, alert_dispatch: FakeEventDispatcher
) -> list[tuple[int, Event]]:
    """Takes each reading in turn and keeps each alert event dispatched at it, with its number,
    the first one 1."""
    alerts: list[tuple[int, Event]] = []
    for number, reading in enumerate(readings, start=1):
        dispatched = len(alert_dispatch.events)
        await reading.take()
        alerts += [(number, event) for event in alert_dispatch.events[dispatched:]]
    return alerts


@dataclass(frozen=True, kw_only=True)
class _StatusWatcherReading(_Reading):
    """Runs ``watcher`` once, which reads its client's next status."""

    watcher: StatusWatcher

    async def take(self) -> None:
        await self.watcher.run_once()


async def _status_alerts(*readings: _StatusReading) -> list[tuple[int, Event]]:
    alert_dispatch, fake_time = FakeEventDispatcher(), FakeTime()
    watcher = StatusWatcher(
        client_name=_AMULED,
        client=FakeStatusClient(list(readings)),
        wall_clock=fake_time.wall,
        monotonic_clock=fake_time.monotonic,
        event_dispatcher=FakeEventDispatcher(),
        status_reading_writer=InMemoryStatusReadingStore((_AMULED,)),
        node_health=build_node_health(event_dispatcher=alert_dispatch),
        client_dependency=client_dependency(_AMULED, status_interval=_A_MINUTE, node_id=NODE_ID),
        channel_dependencies={
            channel: channel_dependency(
                client_name=_AMULED, channel=channel, status_interval=_A_MINUTE, node_id=NODE_ID
            )
            for channel in _CHANNELS
        },
        status_interval=_A_MINUTE,
    )
    return await _alerts(
        [_StatusWatcherReading(watcher=watcher)] * len(readings), alert_dispatch=alert_dispatch
    )


@dataclass(frozen=True, kw_only=True)
class _FreeSpaceReading(_Reading):
    """Has ``meter`` measure ``free`` bytes, then runs ``cycle`` once."""

    free: int
    meter: FakeFreeSpaceMeter
    cycle: DownloadCycle

    async def take(self) -> None:
        self.meter.free = self.free
        await self.cycle.run_once()


async def _disk_alerts(*free_readings: int) -> list[tuple[int, Event]]:
    alert_dispatch, meter = FakeEventDispatcher(), FakeFreeSpaceMeter(free_readings[0])
    cycle = build_cycle(
        client=FakeDownloadClient(),
        tracked_download_store=FakeTrackedDownloadStore(),
        free_space_meter=meter,
        min_free=_FLOOR,
        health_event_dispatcher=alert_dispatch,
    )
    readings = [_FreeSpaceReading(free=free, meter=meter, cycle=cycle) for free in free_readings]
    return await _alerts(readings, alert_dispatch=alert_dispatch)


def _off_its_network(channel: Channel) -> ChannelNotConnectedAlert:
    return ChannelNotConnectedAlert(
        client_name=_AMULED, channel=channel, not_connected_for_seconds=300.0, node_id=NODE_ID
    )


def _back_on_it(channel: Channel) -> ChannelNotConnectedAlertEnded:
    return ChannelNotConnectedAlertEnded(client_name=_AMULED, channel=channel, node_id=NODE_ID)


@pytest.mark.parametrize(
    ("readings", "alerts"),
    [
        pytest.param(
            [make_unreachable()] * 3 + [_ALL_UP] * 3,
            [
                (
                    3,
                    ClientUnreachableAlert(
                        client_name=_AMULED, unreachable_for_seconds=120.0, node_id=NODE_ID
                    ),
                ),
                (6, ClientUnreachableAlertEnded(client_name=_AMULED, node_id=NODE_ID)),
            ],
            id="amuled unreachable",
        ),
        pytest.param(
            [_status(ed2k=_OFF, kad=_UP)] * 6 + [_ALL_UP] * 6,
            [(6, _off_its_network(_ED2K)), (12, _back_on_it(_ED2K))],
            id="ed2k off its network",
        ),
        pytest.param(
            [_status(ed2k=_UP, kad=_OFF)] * 6 + [_ALL_UP] * 6,
            [(6, _off_its_network(_KAD)), (12, _back_on_it(_KAD))],
            id="kad off its network",
        ),
        pytest.param([_ALL_UP] * 15, [], id="healthy from the first reading"),
    ],
)
async def test_each_status_alert_starts_and_ends_at_its_reading(
    *, readings: list[_StatusReading], alerts: list[tuple[int, Event]]
) -> None:
    assert await _status_alerts(*readings) == alerts


async def test_the_disk_alert_starts_at_each_dip_under_its_floor_and_ends_back_at_it() -> None:
    # Two dips, one reading exactly at the floor between them.
    alerts = await _disk_alerts(5 * _GIB, 4 * _GIB, _FLOOR, _FLOOR - 1)
    low = DiskSpaceLowAlert(client_name=_AMULED, min_free_bytes=_FLOOR, node_id=NODE_ID)
    above_again = DiskSpaceLowAlertEnded(client_name=_AMULED, node_id=NODE_ID)
    assert alerts == [(1, low), (3, above_again), (4, low)]
