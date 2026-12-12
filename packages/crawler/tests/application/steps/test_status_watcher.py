"""The status watcher: a reading every minute feeds the channel gauges and the health of the
client and of each channel, whose rules send today's alerts, boot included."""

import contextlib
from collections.abc import Sequence
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.application.ports.driven.status_client import StatusClient
from p2pwatch.application.ports.driven.status_reading_writer import StatusReadingWriter
from p2pwatch.application.steps.job import SupervisedJob
from p2pwatch.application.steps.status_watcher import StatusWatcher
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.domain.client_errors import ClientAuthError, ClientError, ReadRejectedError
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.observability.events import (
    ChannelNotConnectedAlert,
    ChannelNotConnectedAlertEnded,
    ChannelStatusSampled,
    ClientPasswordRefusedAlert,
    ClientPasswordRefusedAlertEnded,
    ClientUnreachable,
    ClientUnreachableAlert,
    ClientUnreachableAlertEnded,
    Event,
)
from p2pwatch.domain.status_reading import (
    ChannelStatus,
    ClientStatus,
    PublishedReading,
    StatusReading,
    channel_dependency,
    client_dependency,
)
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_search_client import make_unreachable
from tests.fakes.adapters.driven.fake_status_client import FakeStatusClient
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.application.steps.node_health import build_node_health
from tests.support.virtual_time import running_virtual_loop

type _Reading = ClientStatus | ClientError

_UP = (True, True)
_LOW_ID = (True, False)  # on the network, not connectable
_DOWN = make_unreachable()
_NODE_ID = NodeId("titar-node-1")
_AMULED = ClientName("amuled")
_CHANNELS = (Channel("ed2k"), Channel("kad"))
_A_MINUTE = timedelta(minutes=1)


class _Dispatched:
    """The events a status watcher dispatches, and its rules' alerts, which the node's health
    dispatches, each timed by ``time_the_latest_alerts``."""

    def __init__(self, fake_time: FakeTime) -> None:
        self.dispatch = FakeEventDispatcher()
        self.alert_dispatch = FakeEventDispatcher()
        self._fake_time, self._start = fake_time, fake_time.monotonic.now()
        self.alerts: list[tuple[float, Event]] = []
        self.health_logger = FakeLogger()
        self.node_health = build_node_health(
            event_dispatcher=self.alert_dispatch, logger=self.health_logger
        )

    def time_the_latest_alerts(self) -> None:
        """Keeps each alert dispatched since the previous call, with the seconds elapsed on the
        monotonic clock."""
        elapsed = (self._fake_time.monotonic.now() - self._start).total_seconds()
        latest = self.alert_dispatch.events[len(self.alerts) :]
        self.alerts += [(elapsed, alert) for alert in latest]


def _status(**channels: tuple[bool, bool | None]) -> ClientStatus:
    return ClientStatus(
        version="3.0.1",
        channels=tuple(
            ChannelStatus(channel=Channel(name), connected=on, connectable=connectable)
            for name, (on, connectable) in channels.items()
        ),
    )


def _status_watcher(
    client_name: ClientName,
    *,
    client: StatusClient,
    fake_time: FakeTime,
    dispatched: _Dispatched,
    status_reading_writer: StatusReadingWriter | None = None,
    channels: Sequence[Channel] = _CHANNELS,
    status_interval: timedelta = _A_MINUTE,
) -> StatusWatcher:
    return StatusWatcher(
        client_name=client_name,
        client=client,
        wall_clock=fake_time.wall,
        monotonic_clock=fake_time.monotonic,
        event_dispatcher=dispatched.dispatch,
        status_reading_writer=status_reading_writer or InMemoryStatusReadingStore((client_name,)),
        node_health=dispatched.node_health,
        client_dependency=client_dependency(
            client_name, status_interval=status_interval, node_id=_NODE_ID
        ),
        channel_dependencies={
            channel: channel_dependency(
                client_name=client_name,
                channel=channel,
                status_interval=status_interval,
                node_id=_NODE_ID,
            )
            for channel in channels
        },
        status_interval=status_interval,
    )


async def _take_iterations(
    watcher: StatusWatcher, *, iterations: int, dispatched: _Dispatched
) -> None:
    for _ in range(iterations):
        await watcher.wait_for_next_iteration()
        await watcher.run_once()
        dispatched.time_the_latest_alerts()


async def _run(
    *readings: _Reading,
    client: ClientName = _AMULED,
    channels: Sequence[Channel] = _CHANNELS,
    status_interval: timedelta = _A_MINUTE,
) -> _Dispatched:
    fake_time = FakeTime()
    dispatched = _Dispatched(fake_time)
    watcher = _status_watcher(
        client,
        client=FakeStatusClient(list(readings)),
        fake_time=fake_time,
        dispatched=dispatched,
        channels=channels,
        status_interval=status_interval,
    )
    await _take_iterations(watcher, iterations=len(readings), dispatched=dispatched)
    return dispatched


async def _alerts(*readings: _Reading) -> list[tuple[float, Event]]:
    return (await _run(*readings)).alerts


async def _alerts_past_refusals(*readings: _Reading) -> list[tuple[float, Event]]:
    """``_alerts``, each refused password raised out of its iteration, as the supervisor takes
    it."""
    fake_time = FakeTime()
    dispatched = _Dispatched(fake_time)
    watcher = _watcher_over(fake_time, *readings, dispatched=dispatched)
    for _ in readings:
        await watcher.wait_for_next_iteration()
        with contextlib.suppress(ClientAuthError):
            await watcher.run_once()
        dispatched.time_the_latest_alerts()
    return dispatched.alerts


def _off_its_network(channel: str, *, client_name: str = _AMULED) -> ChannelNotConnectedAlert:
    return ChannelNotConnectedAlert(
        client_name=ClientName(client_name),
        channel=Channel(channel),
        not_connected_for_seconds=300.0,
        node_id=_NODE_ID,
    )


def _sampled(
    channel: str, *, connected: bool | None, connectable: bool | None
) -> ChannelStatusSampled:
    return ChannelStatusSampled(
        client_name=_AMULED, channel=Channel(channel), connected=connected, connectable=connectable
    )


_KAD_OFF = _off_its_network("kad")
_UNREACHABLE = ClientUnreachableAlert(
    client_name=_AMULED, unreachable_for_seconds=120.0, node_id=_NODE_ID
)
_REACHABLE_AGAIN = ClientUnreachableAlertEnded(client_name=_AMULED, node_id=_NODE_ID)


@pytest.mark.asyncio
async def test_a_node_in_low_id_for_ten_minutes_alerts_nothing() -> None:
    # Low-ID is the default state, not an outage: the dashboard and the metrics show it.
    dispatched = await _run(*[_status(ed2k=_LOW_ID, kad=_LOW_ID)] * 11)
    assert dispatched.alerts == []
    assert dispatched.health_logger.lines == []


@pytest.mark.asyncio
async def test_a_channel_failing_for_four_minutes_never_alerts() -> None:
    alerts = await _alerts(*[_status(ed2k=(False, None))] * 5, _status(ed2k=_UP))
    assert alerts == []


@pytest.mark.asyncio
async def test_off_the_network_alerts_whatever_the_client_and_channel() -> None:
    dispatched = await _run(
        *[_status(x=(False, None))] * 6, client=ClientName("fake"), channels=(Channel("x"),)
    )
    assert dispatched.alerts == [(300.0, _off_its_network("x", client_name="fake"))]
    assert (
        LoggedLine(level="warning", message="channel fake x, not connected: healthy to failing")
        in dispatched.health_logger.lines
    )


@pytest.mark.asyncio
async def test_off_the_network_ends_at_the_sixth_reading_back_on_it() -> None:
    alerts = await _alerts(*[_status(kad=(False, None))] * 6, *[_status(kad=_UP)] * 6)
    back_on_it = ChannelNotConnectedAlertEnded(
        client_name=_AMULED, channel=Channel("kad"), node_id=_NODE_ID
    )
    assert alerts == [(300.0, _KAD_OFF), (660.0, back_on_it)]


@pytest.mark.asyncio
async def test_an_unreachable_reading_between_two_runs_off_the_network_ends_nothing() -> None:
    # The unknown reading records nothing: the channel stays failing, so no end, no second alert.
    off = _status(kad=(False, None))
    alerts = await _alerts(*[off] * 6, _DOWN, *[off] * 6)
    assert alerts == [(300.0, _KAD_OFF)]


@pytest.mark.asyncio
async def test_unreachable_alerts_at_two_minutes_and_ends_at_the_third_answer() -> None:
    dispatched = await _run(_DOWN, _DOWN, _DOWN, *[_status(ed2k=_UP)] * 3)
    assert dispatched.alerts == [(120.0, _UNREACHABLE), (300.0, _REACHABLE_AGAIN)]
    assert (
        dispatched.dispatch.events_of(ClientUnreachable)
        == [ClientUnreachable(client_name=_AMULED)] * 3
    )
    unreachable_lines = [
        line
        for line in dispatched.health_logger.lines
        if line.message.startswith("client amuled, unreachable: ")
    ]
    assert unreachable_lines == [
        LoggedLine(level="warning", message="client amuled, unreachable: healthy to failing"),
        LoggedLine(level="info", message="client amuled, unreachable: failing to healthy"),
    ]


@pytest.mark.asyncio
async def test_a_status_interval_of_2_s_reads_every_2_s_and_alerts_unreachable_for_4_s() -> None:
    dispatched = await _run(_DOWN, _DOWN, _DOWN, status_interval=timedelta(seconds=2))
    assert dispatched.alerts == [
        (
            4.0,
            ClientUnreachableAlert(
                client_name=_AMULED, unreachable_for_seconds=4.0, node_id=_NODE_ID
            ),
        )
    ]


@pytest.mark.asyncio
async def test_amuled_down_3_min_then_answering_3_min_over_and_over_alerts_and_ends_each_time() -> (
    None
):
    alerts = await _alerts(*([_DOWN] * 3 + [_status(ed2k=_UP)] * 3) * 3)
    assert alerts == [
        (120.0, _UNREACHABLE),
        (300.0, _REACHABLE_AGAIN),
        (480.0, _UNREACHABLE),
        (660.0, _REACHABLE_AGAIN),
        (840.0, _UNREACHABLE),
        (1020.0, _REACHABLE_AGAIN),
    ]


@pytest.mark.asyncio
async def test_a_start_with_every_dependency_healthy_logs_no_change_of_health() -> None:
    dispatched = await _run(*[_status(ed2k=_UP, kad=_UP)] * 10)
    assert dispatched.health_logger.lines == []


@pytest.mark.asyncio
async def test_an_operation_the_api_refuses_reads_as_unreachable() -> None:
    # A route a weekly aMule bump renamed: /version answers 404 not_found.
    refused = ReadRejectedError("GET /api/v1/version: 404 not_found: no route")
    alerts = await _alerts(refused, refused, refused)
    assert alerts == [(120.0, _UNREACHABLE)]


@pytest.mark.asyncio
async def test_a_refused_password_raises_out_of_the_iteration() -> None:
    with pytest.raises(ClientAuthError):
        await _run(ClientAuthError("amuleapi refused the admin password"), _status(ed2k=_UP))


_REFUSED = ClientAuthError("amuleapi refused the admin password")
_PASSWORD_REFUSED = ClientPasswordRefusedAlert(client_name=_AMULED, node_id=_NODE_ID)


@pytest.mark.asyncio
async def test_a_refused_password_alerts_at_the_first_refused_reading_once() -> None:
    alerts = await _alerts_past_refusals(_status(ed2k=_UP), _REFUSED, _REFUSED)
    assert alerts == [(60.0, _PASSWORD_REFUSED)]


@pytest.mark.asyncio
async def test_a_refused_password_ends_at_the_first_answered_reading() -> None:
    alerts = await _alerts_past_refusals(_REFUSED, _REFUSED, _status(ed2k=_UP))
    assert alerts == [
        (0.0, _PASSWORD_REFUSED),
        (120.0, ClientPasswordRefusedAlertEnded(client_name=_AMULED, node_id=_NODE_ID)),
    ]


@pytest.mark.asyncio
async def test_an_unreachable_reading_tells_nothing_of_the_password() -> None:
    # Neither an end nor a second alert: amuled did not answer, so it refused nothing.
    alerts = await _alerts_past_refusals(_REFUSED, _DOWN, _REFUSED)
    assert alerts == [(0.0, _PASSWORD_REFUSED)]


@pytest.mark.asyncio
async def test_no_channel_connected_fails_each_channel_and_nothing_of_the_client() -> None:
    dispatched = await _run(*[_status(ed2k=(False, None), kad=(False, None))] * 6)
    failing = [line for line in dispatched.health_logger.lines if line.level == "warning"]
    assert [line.message for line in failing] == [
        "channel amuled ed2k, not connected: healthy to failing",
        "channel amuled kad, not connected: healthy to failing",
    ]


@pytest.mark.asyncio
async def test_unreachable_for_one_minute_never_alerts() -> None:
    assert await _alerts(_DOWN, _DOWN, _status(ed2k=_UP)) == []


@pytest.mark.asyncio
async def test_while_unreachable_the_channels_keep_their_latest_readings() -> None:
    # The two readings after the outage complete the channel's six; the third ends the client's.
    off = _status(ed2k=(False, None))
    alerts = await _alerts(*[off] * 4, *[_DOWN] * 5, *[off] * 6)
    assert alerts == [
        (360.0, _UNREACHABLE),
        (600.0, _off_its_network("ed2k")),
        (660.0, _REACHABLE_AGAIN),
    ]


@pytest.mark.asyncio
async def test_each_reading_samples_every_channel_and_unreachable_makes_them_unknown() -> None:
    dispatched = await _run(_DOWN, _status(ed2k=_UP, kad=(False, None)), _DOWN)
    unknown = [_sampled(channel, connected=None, connectable=None) for channel in _CHANNELS]
    assert dispatched.dispatch.events == [
        ClientUnreachable(client_name=_AMULED),
        *unknown,
        _sampled("ed2k", connected=True, connectable=True),
        _sampled("kad", connected=False, connectable=None),
        ClientUnreachable(client_name=_AMULED),
        *unknown,
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reading", "published"), [(_status(ed2k=_UP), _status(ed2k=_UP)), (_DOWN, None)]
)
async def test_each_reading_is_published_with_its_wall_and_monotonic_instants(
    *, reading: _Reading, published: ClientStatus | None
) -> None:
    fake_time = FakeTime()
    fake_time.step_wall(timedelta(hours=1))  # the two clocks diverge: each instant shows its clock
    status_reading_store = InMemoryStatusReadingStore((ClientName("amuled"),))
    dispatched = _Dispatched(fake_time)
    watcher = _status_watcher(
        ClientName("amuled"),
        client=FakeStatusClient([_status(kad=_UP), reading]),
        fake_time=fake_time,
        dispatched=dispatched,
        status_reading_writer=status_reading_store,
    )
    await _take_iterations(watcher, iterations=2, dispatched=dispatched)
    assert status_reading_store.read_readings() == {
        "amuled": PublishedReading(
            reading=StatusReading(read_at=fake_time.wall.now(), status=published),
            published_at=fake_time.monotonic.now(),
        )
    }


def _watcher_over(
    fake_time: FakeTime, *readings: _Reading, dispatched: _Dispatched | None = None
) -> StatusWatcher:
    return _status_watcher(
        _AMULED,
        client=FakeStatusClient(list(readings)),
        fake_time=fake_time,
        dispatched=dispatched or _Dispatched(fake_time),
    )


@pytest.mark.asyncio
async def test_the_first_reading_waits_nothing() -> None:
    fake_time = FakeTime()
    await _watcher_over(fake_time).wait_for_next_iteration()
    assert fake_time.sleeps == []


@pytest.mark.asyncio
async def test_the_next_reading_waits_what_is_left_of_the_minute_since_the_latest_one_ended() -> (
    None
):
    fake_time = FakeTime()
    watcher = _watcher_over(fake_time, _status(ed2k=_UP))
    await watcher.run_once()
    fake_time.advance(timedelta(seconds=20))
    await watcher.wait_for_next_iteration()
    assert fake_time.sleeps == [timedelta(seconds=40)]


@pytest.mark.asyncio
async def test_a_minute_already_past_the_latest_reading_starts_the_next_at_once() -> None:
    fake_time = FakeTime()
    watcher = _watcher_over(fake_time, _status(ed2k=_UP))
    await watcher.run_once()
    fake_time.advance(timedelta(seconds=90))
    await watcher.wait_for_next_iteration()
    assert fake_time.sleeps == []


@pytest.mark.asyncio
async def test_a_reading_that_raised_waits_a_full_minute_before_the_next() -> None:
    fake_time = FakeTime()
    watcher = _watcher_over(fake_time, ClientAuthError("amuleapi refused the admin password"))
    with pytest.raises(ClientAuthError):
        await watcher.run_once()
    await watcher.wait_for_next_iteration()
    assert fake_time.sleeps == [timedelta(seconds=60)]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_password_refused_at_every_reading_alerts_once_and_the_node_runs_on() -> None:
    loop = running_virtual_loop()
    refused = ClientAuthError("amuleapi refused the admin password")
    dispatched = _Dispatched(FakeTime())
    monotonic_clock = FakeLoopMonotonicClock(loop)
    watcher = StatusWatcher(
        client_name=_AMULED,
        client=FakeStatusClient([refused] * 5),
        wall_clock=FakeLoopWallClock(loop),
        monotonic_clock=monotonic_clock,
        event_dispatcher=dispatched.dispatch,
        status_reading_writer=InMemoryStatusReadingStore((_AMULED,)),
        node_health=dispatched.node_health,
        client_dependency=client_dependency(_AMULED, status_interval=_A_MINUTE, node_id=_NODE_ID),
        channel_dependencies={},
        status_interval=_A_MINUTE,
    )
    shutdown_request, logger = AsyncioShutdownRequestStore(), FakeLogger()
    loop.call_later(4 * 60.0 + 1.0, shutdown_request.set_shutdown_requested)
    supervisor = Supervisor(
        jobs=[SupervisedJob(job=watcher, time_limit=timedelta(hours=1))],
        shutdown_request_reader=shutdown_request,
        monotonic_clock=monotonic_clock,
        node_health=dispatched.node_health,
        node_id=_NODE_ID,
        logger=logger,
    )

    # Returns at the shutdown, with no exception: the node ran on.
    await supervisor.supervise()

    # A refused password is an expected error: no iteration met a bug.
    message = "status reading amuled: amuleapi refused the admin password"
    assert logger.lines == [LoggedLine(level="warning", message=message)] * 5
    assert dispatched.alert_dispatch.events == [_PASSWORD_REFUSED]


def test_the_status_reading_is_named_after_its_client() -> None:
    assert str(_watcher_over(FakeTime())) == "status reading amuled"
