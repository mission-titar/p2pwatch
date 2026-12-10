"""The webui's thread watch: every minute, whether the webui's thread still runs; a thread that has
ended is relaunched, then counts as a bug of the watch, three in a row opening its alert."""

import asyncio
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.steps.job import SupervisedJob
from p2pwatch.application.steps.supervisor import Supervisor
from p2pwatch.application.steps.webui_thread_watch import (
    WebuiThreadEndedError,
    WebuiThreadWatch,
)
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import JobBugsAlert, JobBugsAlertEnded
from tests.fakes.adapters.driven.fake_logger import FakeLogger
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_shutdown_request_store import FakeShutdownRequestStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.application.steps.node_health import build_node_health
from tests.support.virtual_time import EPOCH, running_virtual_loop


class _Webui:
    """The webui on its latest thread, running until the test ends it; each relaunch serves it on a
    thread built anew, ended at once, its port held elsewhere, unless
    ``relaunched_threads_serve``."""

    def __init__(self, *, relaunched_threads_serve: bool = True) -> None:
        self.alive = True
        self.relaunched_at: list[float] = []
        self._relaunched_threads_serve = relaunched_threads_serve

    def is_alive(self) -> bool:
        return self.alive

    def end(self) -> None:
        self.alive = False

    async def relaunch(self) -> None:
        self.relaunched_at.append(asyncio.get_running_loop().time())
        self.alive = self._relaunched_threads_serve


def _watch(webui: _Webui, *, fake_time: FakeTime | None = None) -> WebuiThreadWatch:
    clock = (fake_time or FakeTime()).monotonic
    return WebuiThreadWatch(
        thread_alive=webui.is_alive, relaunch=webui.relaunch, monotonic_clock=clock
    )


@pytest.mark.asyncio
async def test_an_iteration_over_a_running_thread_relaunches_nothing_and_raises_nothing() -> None:
    webui = _Webui()

    await _watch(webui).run_once()

    assert webui.relaunched_at == []


@pytest.mark.asyncio
async def test_an_iteration_over_an_ended_thread_relaunches_it_then_raises_a_bug() -> None:
    webui = _Webui()
    watch = _watch(webui)
    webui.end()

    with pytest.raises(WebuiThreadEndedError) as raised:
        await watch.run_once()

    assert (len(webui.relaunched_at), webui.alive) == (1, True)
    # A bug, never an expected error: the supervisor counts it, and three in a row alert.
    assert not isinstance(raised.value, ExpectedError)
    assert str(raised.value) == "the webui's thread had ended: relaunched"


@pytest.mark.asyncio
async def test_each_iteration_waits_a_minute_the_first_included() -> None:
    fake_time = FakeTime()
    watch = _watch(_Webui(), fake_time=fake_time)

    for _ in range(2):
        await watch.wait_for_next_iteration()
        await watch.run_once()

    assert fake_time.sleeps == [timedelta(minutes=1), timedelta(minutes=1)]


def test_the_log_names_it_webui_thread_watch() -> None:
    assert str(_watch(_Webui())) == "webui thread watch"


async def _watched_until(
    *, webui: _Webui, seconds: float, logger: FakeLogger
) -> InMemoryOpenAlertStore:
    """Has the supervisor take the iterations of ``webui``'s watch, the first job of its list, until
    the shutdown requested at ``seconds``; returns the alerts left open."""
    loop = running_virtual_loop()
    open_alerts = InMemoryOpenAlertStore()
    shutdown_request = FakeShutdownRequestStore()
    loop.call_later(seconds, shutdown_request.set_shutdown_requested)
    watch = WebuiThreadWatch(
        thread_alive=webui.is_alive,
        relaunch=webui.relaunch,
        monotonic_clock=FakeLoopMonotonicClock(loop),
    )
    supervisor = Supervisor(
        jobs=[SupervisedJob(job=watch, time_limit=timedelta(minutes=5))],
        shutdown_request_reader=shutdown_request,
        monotonic_clock=FakeLoopMonotonicClock(loop),
        node_health=build_node_health(
            open_alert_writer=open_alerts, wall_clock=FakeLoopWallClock(loop)
        ),
        node_id=NodeId("n1"),
        logger=logger,
    )
    await supervisor.supervise()
    return open_alerts


def _bug_lines(logger: FakeLogger) -> int:
    return sum(1 for line in logger.lines if line.message == "bug in webui thread watch")


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_thread_ended_is_relaunched_at_the_watch_s_next_look_one_bug_and_no_alert() -> None:
    webui = _Webui()
    logger = FakeLogger()
    # Ended between the watch's first look, at 60 s, which found it running, and its second.
    running_virtual_loop().call_later(90.0, webui.end)

    open_alerts = await _watched_until(webui=webui, seconds=600.0, logger=logger)

    assert webui.relaunched_at == [120.0]
    assert _bug_lines(logger) == 1
    assert open_alerts.read_open_alerts() == ()


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_threads_ending_at_each_relaunch_are_relaunched_every_minute_the_third_alerting() -> (
    None
):
    webui = _Webui(relaunched_threads_serve=False)
    webui.end()  # its bind failed: the port is held elsewhere
    logger = FakeLogger()

    open_alerts = await _watched_until(webui=webui, seconds=250.0, logger=logger)

    assert webui.relaunched_at == [60.0, 120.0, 180.0, 240.0]
    assert _bug_lines(logger) == 4
    alert = HealthAlert(
        when_failing=JobBugsAlert(job_name="webui thread watch", in_a_row=3, node_id=NodeId("n1")),
        when_healthy_again=JobBugsAlertEnded(
            job_name="webui thread watch", in_a_row=3, node_id=NodeId("n1")
        ),
    )
    assert [
        (open_alert.alert, (open_alert.opened_at - EPOCH).total_seconds())
        for open_alert in open_alerts.read_open_alerts()
    ] == [(alert, 180.0)]
