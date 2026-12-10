"""The supervisor takes each job's iterations, each after its wait, until the shutdown is requested,
whoever asks for it, then cancels every job.

An iteration that raises fails alone: an expected error is one warning line, any other exception is
a bug, logged with its trace, and its job's next iteration comes at least 60 s later. An iteration
still running at its job's time limit is cut, and counts as a bug of its job, three in a row
opening its alert, which three iterations in a row without a bug end, every other job going on.
The timed tests share one simulated time, on the virtual-time loop.
"""

import asyncio
import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.steps.job import Job, SupervisedJob
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.supervisor import WAIT_AFTER_A_BUG, Supervisor
from p2pwatch.domain.client_errors import SearchFailedError
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import Event, JobBugsAlert, JobBugsAlertEnded
from tests.fakes.adapters.driven.fake_blocking_monotonic_clock import FakeBlockingMonotonicClock
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_shutdown_request_store import FakeShutdownRequestStore
from tests.support.application.steps.node_health import build_node_health
from tests.support.virtual_time import EPOCH, running_virtual_loop

# Every wait on a job's start is bounded: a job that never starts would hang the test.
_START_BOUND_SECONDS = 1.0
_AFTER_A_BUG = WAIT_AFTER_A_BUG.total_seconds()
# Longer than any of these tests: an iteration is cut only where a test sets a shorter limit.
_DAY = timedelta(days=1)


class _CountedJob(Job):
    """Notes each wait and each iteration, neither of which suspends; its last iteration requests
    the shutdown."""

    def __init__(self, *, iterations: int) -> None:
        self.calls: list[str] = []
        self.shutdown_request = FakeShutdownRequestStore()
        self._iterations_left = iterations

    def __str__(self) -> str:
        return "counted job"

    async def wait_for_next_iteration(self) -> None:
        self.calls.append("wait")

    async def run_once(self) -> None:
        self.calls.append("iteration")
        self._iterations_left -= 1
        if self._iterations_left == 0:
            self.shutdown_request.set_shutdown_requested()


class _TimedJob(Job):
    """Waits ``wait_seconds`` before each iteration, the first included, and notes when each
    iteration starts; each iteration raises the next of ``errors``, until they run out."""

    def __init__(self, name: str, *, wait_seconds: float, errors: Iterable[Exception] = ()) -> None:
        self._name = name
        self._wait_seconds = wait_seconds
        self._errors = iter(errors)
        self.iterations: list[float] = []

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_iteration(self) -> None:
        await asyncio.sleep(self._wait_seconds)  # noqa: TID251

    async def run_once(self) -> None:
        self.iterations.append(asyncio.get_running_loop().time())
        error = next(self._errors, None)
        if error is not None:
            raise error


class _JobRaisingFromAKeyError(Job):
    """Waits a second, then its iteration raises a ``RuntimeError`` from the ``KeyError`` it was
    handling, as a mapping bug would."""

    def __init__(self) -> None:
        self.missing = KeyError("channels")

    def __str__(self) -> str:
        return "status reading amuled"

    async def wait_for_next_iteration(self) -> None:
        await asyncio.sleep(1.0)  # noqa: TID251

    async def run_once(self) -> None:
        try:
            raise self.missing
        except KeyError as missing:
            raise RuntimeError("a mapping bug") from missing


class _BlockedJob(Job):
    """A job whose first iteration never ends on its own; it notes its cancellation in
    ``events``."""

    def __init__(self, name: str, *, events: list[str]) -> None:
        self._name = name
        self._events = events
        self.started = asyncio.Event()

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_iteration(self) -> None:
        """Waits for nothing: the first iteration starts at once."""

    async def run_once(self) -> None:
        self.started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self._events.append(f"{self._name} cancelled")
            raise


class _HungJob(Job):
    """A job whose iterations never end on their own; it notes when each iteration starts and when
    it is cut."""

    def __init__(self, name: str = "hung job") -> None:
        self._name = name
        self.iterations: list[float] = []
        self.cut_at: list[float] = []

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_iteration(self) -> None:
        """Waits for nothing: each iteration starts at once."""

    async def run_once(self) -> None:
        loop = asyncio.get_running_loop()
        self.iterations.append(loop.time())
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cut_at.append(loop.time())
            raise


class _JobWhoseWaitRaises(Job):
    """A job whose wait raises, as a bug in it would."""

    def __str__(self) -> str:
        return "job whose wait raises"

    async def wait_for_next_iteration(self) -> None:
        raise ValueError("a wait raised")

    async def run_once(self) -> None:
        """Never reached: its wait raises first."""


class _JobStoppingTheNode(Job):
    """Requests the shutdown at each iteration, as the webui's restart button does; never waits."""

    def __init__(self) -> None:
        self.shutdown_request = FakeShutdownRequestStore()
        self.iterations = 0

    def __str__(self) -> str:
        return "job stopping the node"

    async def wait_for_next_iteration(self) -> None:
        """Waits for nothing: each iteration starts at once."""

    async def run_once(self) -> None:
        self.iterations += 1
        self.shutdown_request.set_shutdown_requested()


def _supervised(*jobs: Job, time_limit: timedelta = _DAY) -> list[SupervisedJob]:
    """Each of ``jobs`` with ``time_limit``."""
    return [SupervisedJob(job=job, time_limit=time_limit) for job in jobs]


async def _supervise(
    shutdown_request: FakeShutdownRequestStore,
    /,
    *jobs: SupervisedJob,
) -> None:
    """Takes the iterations of ``jobs`` until the shutdown is requested through
    ``shutdown_request``, in the tests where no iteration meets a bug or its time limit: the clock's
    sleep never ends."""
    supervisor = Supervisor(
        jobs=jobs,
        shutdown_request_reader=shutdown_request,
        monotonic_clock=FakeBlockingMonotonicClock(),
        node_health=build_node_health(),
        node_id=NodeId("n1"),
        logger=FakeLogger(),
    )
    await supervisor.supervise()


async def _supervise_until(
    *jobs: Job | SupervisedJob,
    seconds: float,
    logger: FakeLogger | None = None,
    time_limit: timedelta = _DAY,
    node_health: NodeHealth | None = None,
) -> None:
    """Takes the iterations of ``jobs``, each a job alone with ``time_limit``, until the shutdown
    requested at ``seconds``, their alerts opened through ``node_health``."""
    loop = running_virtual_loop()
    shutdown_request = FakeShutdownRequestStore()
    loop.call_later(seconds, shutdown_request.set_shutdown_requested)
    supervisor = Supervisor(
        jobs=[
            job if isinstance(job, SupervisedJob) else _supervised(job, time_limit=time_limit)[0]
            for job in jobs
        ],
        shutdown_request_reader=shutdown_request,
        monotonic_clock=FakeLoopMonotonicClock(loop),
        node_health=node_health or build_node_health(),
        node_id=NodeId("n1"),
        logger=logger or FakeLogger(),
    )
    await supervisor.supervise()


@pytest.mark.asyncio
async def test_each_iteration_comes_after_its_wait_the_first_included() -> None:
    job = _CountedJob(iterations=2)

    await asyncio.wait_for(_supervise(job.shutdown_request, *_supervised(job)), 1.0)

    # Its last wait, which never suspends, ends before the supervision cancels it: no iteration
    # after.
    assert job.calls == ["wait", "iteration", "wait", "iteration", "wait"]


@pytest.mark.asyncio
async def test_an_iteration_that_never_suspends_still_lets_other_tasks_run_after_it() -> None:
    job = _CountedJob(iterations=3)
    supervision = asyncio.create_task(_supervise(job.shutdown_request, *_supervised(job)))

    await asyncio.sleep(0)  # noqa: TID251  # the supervisor starts the job's task
    await asyncio.sleep(0)  # noqa: TID251  # the job takes its first iteration, then lets this test run

    assert job.calls == ["wait", "iteration"]
    await asyncio.wait_for(supervision, 1.0)


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_it_takes_the_iterations_of_each_job_of_its_list() -> None:
    watch = _TimedJob("webui thread watch", wait_seconds=10.0)
    search = _TimedJob("search 'keroro' amuled kad", wait_seconds=10.0)
    sending = _TimedJob("notification sending discord community", wait_seconds=10.0)

    await _supervise_until(watch, search, sending, seconds=35.0)

    assert watch.iterations == search.iterations == sending.iterations == [10.0, 20.0, 30.0]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_expected_error_fails_its_iteration_alone_in_one_warning_line() -> None:
    logger = FakeLogger()
    refused = _TimedJob(
        "search 'keroro' amuled kad",
        wait_seconds=10.0,
        errors=itertools.repeat(SearchFailedError("amuled refused the search")),
    )
    searching = _TimedJob("search 'keroro' amuled ed2k", wait_seconds=10.0)

    await _supervise_until(refused, searching, seconds=35.0, logger=logger)

    # Neither waits longer than its own wait: an expected error is no bug.
    assert refused.iterations == searching.iterations == [10.0, 20.0, 30.0]
    message = "search 'keroro' amuled kad: amuled refused the search"
    assert logger.lines == [LoggedLine(level="warning", message=message)] * 3


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_bug_fails_its_iteration_alone_logged_with_its_trace() -> None:
    logger = FakeLogger()
    bug = KeyError("channels")
    broken = _TimedJob("status reading amuled", wait_seconds=1.0, errors=itertools.repeat(bug))
    searching = _TimedJob("search 'keroro' amuled ed2k", wait_seconds=30.0)

    await _supervise_until(broken, searching, seconds=100.0, logger=logger)

    assert searching.iterations == [30.0, 60.0, 90.0]
    assert broken.iterations == [1.0, 61.0]
    bug_line = LoggedLine(level="error", message="bug in status reading amuled", error=bug)
    assert logger.lines == [bug_line, bug_line]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_bug_is_logged_with_the_exception_it_was_raised_from() -> None:
    logger = FakeLogger()
    broken = _JobRaisingFromAKeyError()

    await _supervise_until(broken, seconds=30.0, logger=logger)

    [bug_line] = logger.lines
    assert bug_line.message == "bug in status reading amuled"
    assert bug_line.error is not None
    assert bug_line.error.__cause__ is broken.missing


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_two_iterations_of_a_job_meeting_a_bug_at_once_are_never_closer_than_60_s() -> None:
    # Its own wait is 1 s: without the 60 s after a bug, its iterations would follow each other.
    broken = _TimedJob("broken", wait_seconds=1.0, errors=itertools.repeat(RuntimeError("bug")))

    await _supervise_until(broken, seconds=2.0 + 2 * _AFTER_A_BUG)

    assert broken.iterations[:3] == [1.0, 1.0 + _AFTER_A_BUG, 1.0 + 2 * _AFTER_A_BUG]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_after_a_bug_a_wait_of_its_own_longer_than_60_s_is_waited_alone() -> None:
    broken_once = _TimedJob("broken once", wait_seconds=100.0, errors=[RuntimeError("bug")])

    await _supervise_until(broken_once, seconds=250.0)

    # The later of the two waits, never their sum.
    assert broken_once.iterations == [100.0, 200.0]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_iteration_still_running_at_its_time_limit_is_cut_as_a_bug_its_job_going_on() -> (
    None
):
    logger = FakeLogger()
    hung = _HungJob()
    stop_at = 2 * (30.0 + _AFTER_A_BUG) + 1.0

    await _supervise_until(hung, seconds=stop_at, logger=logger, time_limit=timedelta(seconds=30))

    # Each iteration cut at 30 s, then the 60 s after a bug before the next; the last one at the
    # stop.
    assert hung.iterations == [0.0, 30.0 + _AFTER_A_BUG, 2 * (30.0 + _AFTER_A_BUG)]
    assert hung.cut_at == [30.0, 30.0 + _AFTER_A_BUG + 30.0, stop_at]
    cut_line = LoggedLine(level="error", message="hung job: past its time limit of 30 s")
    assert logger.lines == [cut_line, cut_line]


def _bugs_alert(job_name: str) -> HealthAlert:
    """The alert of ``job_name``'s bugs, such as a search's, on node ``n1``."""
    return HealthAlert(
        when_failing=JobBugsAlert(job_name=job_name, in_a_row=3, node_id=NodeId("n1")),
        when_healthy_again=JobBugsAlertEnded(job_name=job_name, in_a_row=3, node_id=NodeId("n1")),
    )


def _health_keeping(open_alerts: InMemoryOpenAlertStore) -> NodeHealth:
    """The node's health keeping its open alerts in ``open_alerts``, opened at the loop's time."""
    return build_node_health(
        open_alert_writer=open_alerts, wall_clock=FakeLoopWallClock(running_virtual_loop())
    )


def _opened(open_alerts: InMemoryOpenAlertStore) -> list[tuple[HealthAlert, float]]:
    """Each alert open, and the second it opened at on the virtual-time loop."""
    return [
        (open_alert.alert, (open_alert.opened_at - EPOCH).total_seconds())
        for open_alert in open_alerts.read_open_alerts()
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_job_meeting_a_bug_at_three_iterations_in_a_row_opens_its_alert_others_go_on() -> (
    None
):
    open_alerts = InMemoryOpenAlertStore()
    bug = KeyError("results")
    broken = _TimedJob("search 'keroro' amuled ed2k", wait_seconds=10.0, errors=[bug] * 3)
    searching = _TimedJob("search 'keroro' amuled kad", wait_seconds=10.0)

    await _supervise_until(
        broken,
        searching,
        seconds=185.0,
        node_health=_health_keeping(open_alerts),
    )

    # Its third bug, at 130 s, stops no job: the other's iterations go on every 10 s.
    assert broken.iterations == [10.0, 70.0, 130.0]
    assert searching.iterations == [10.0 * iteration for iteration in range(1, 19)]
    assert _opened(open_alerts) == [(_bugs_alert("search 'keroro' amuled ed2k"), 130.0)]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_a_job_meeting_a_bug_at_every_iteration_for_an_hour_keeps_its_one_alert_open() -> (
    None
):
    open_alerts = InMemoryOpenAlertStore()
    bug = KeyError("results")
    broken = _TimedJob(
        "search 'keroro' amuled ed2k", wait_seconds=10.0, errors=itertools.repeat(bug)
    )
    searching = _TimedJob("search 'keroro' amuled kad", wait_seconds=10.0)

    await _supervise_until(
        broken,
        searching,
        seconds=3605.0,
        node_health=_health_keeping(open_alerts),
    )

    assert _opened(open_alerts) == [(_bugs_alert("search 'keroro' amuled ed2k"), 130.0)]
    assert broken.iterations == [10.0 + 60.0 * iteration for iteration in range(60)]
    assert searching.iterations == [10.0 * iteration for iteration in range(1, 361)]


@dataclass(frozen=True, kw_only=True)
class _OpenAlertsRead:
    """Keeps in ``held`` the alerts ``open_alerts`` holds at each call."""

    open_alerts: InMemoryOpenAlertStore
    held: list[list[HealthAlert]]

    def __call__(self) -> None:
        self.held.append([open_alert.alert for open_alert in self.open_alerts.read_open_alerts()])


def _open_at(*seconds: float, open_alerts: InMemoryOpenAlertStore) -> list[list[HealthAlert]]:
    """The alerts open at each of ``seconds``, filled as the loop reaches each."""
    held: list[list[HealthAlert]] = []
    read = _OpenAlertsRead(open_alerts=open_alerts, held=held)
    for at in seconds:
        running_virtual_loop().call_later(at, read)
    return held


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_the_alert_of_a_job_s_bugs_ends_at_its_third_iteration_in_a_row_without_a_bug() -> (
    None
):
    open_alerts = InMemoryOpenAlertStore()
    broken = _TimedJob("status reading amuled", wait_seconds=10.0, errors=[KeyError("ed2k")] * 3)
    held = _open_at(205.0, 215.0, open_alerts=open_alerts)

    await _supervise_until(
        broken,
        seconds=225.0,
        node_health=_health_keeping(open_alerts),
    )

    # Its third bug, at 130 s, opens its alert; its iterations at 190, 200 and 210 s, each without
    # one.
    assert broken.iterations == [10.0, 70.0, 130.0, 190.0, 200.0, 210.0, 220.0]
    assert held == [[_bugs_alert("status reading amuled")], []]


@dataclass(frozen=True, kw_only=True)
class _DispatchRaising:
    """A dispatch raising ``refused`` at each event."""

    refused: Exception

    async def __call__(self, event: Event) -> None:
        raise self.refused


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_opening_of_a_job_s_alert_that_raises_fails_that_iteration_alone() -> None:
    logger = FakeLogger()
    refused = RuntimeError("an alert the outbox cannot hold")
    bug = KeyError("results")
    broken = _TimedJob("search 'keroro' amuled ed2k", wait_seconds=10.0, errors=[bug] * 3)
    searching = _TimedJob("search 'keroro' amuled kad", wait_seconds=10.0)

    await _supervise_until(
        broken,
        searching,
        seconds=135.0,
        node_health=build_node_health(dispatch=_DispatchRaising(refused=refused)),
        logger=logger,
    )

    assert searching.iterations == [10.0 * iteration for iteration in range(1, 14)]
    bug_in = "bug in search 'keroro' amuled ed2k"
    assert [line for line in logger.lines if line.message == bug_in] == [
        *[LoggedLine(level="error", message=bug_in, error=bug)] * 3,
        LoggedLine(level="error", message=bug_in, error=refused),
    ]


@dataclass(frozen=True, kw_only=True)
class _DispatchRaisingAtTheEnd:
    """A dispatch raising ``refused`` at the end of a job's bugs alert, at no other event."""

    refused: Exception

    async def __call__(self, event: Event) -> None:
        if isinstance(event, JobBugsAlertEnded):
            raise self.refused


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_an_end_of_a_job_s_alert_that_raises_fails_that_iteration_alone_next_60_s_later() -> (
    None
):
    logger = FakeLogger()
    refused = RuntimeError("an end the outbox cannot hold")
    bug = KeyError("results")
    broken = _TimedJob("search 'keroro' amuled ed2k", wait_seconds=10.0, errors=[bug] * 3)
    searching = _TimedJob("search 'keroro' amuled kad", wait_seconds=10.0)

    await _supervise_until(
        broken,
        searching,
        seconds=275.0,
        node_health=build_node_health(dispatch=_DispatchRaisingAtTheEnd(refused=refused)),
        logger=logger,
    )

    # Its third iteration without a bug, at 210 s, ends its alert, which raises: the next comes 60 s
    # on.
    assert broken.iterations == [10.0, 70.0, 130.0, 190.0, 200.0, 210.0, 270.0]
    assert searching.iterations == [10.0 * iteration for iteration in range(1, 28)]
    bug_in = "bug in search 'keroro' amuled ed2k"
    assert [line for line in logger.lines if line.message == bug_in] == [
        *[LoggedLine(level="error", message=bug_in, error=bug)] * 3,
        LoggedLine(level="error", message=bug_in, error=refused),
    ]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_after_an_iteration_that_worked_the_job_waits_its_own_wait_alone_again() -> None:
    broken_once = _TimedJob("broken once", wait_seconds=10.0, errors=[RuntimeError("bug")])

    await _supervise_until(broken_once, seconds=95.0)

    assert broken_once.iterations == [
        10.0,
        10.0 + _AFTER_A_BUG,
        20.0 + _AFTER_A_BUG,
        30.0 + _AFTER_A_BUG,
    ]


@pytest.mark.parametrize(
    "errors",
    [(), itertools.repeat(SearchFailedError("amuled refused the search"))],
    ids=["iterations that worked", "iterations that met an expected error"],
)
@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_iterations_without_a_bug_open_no_alert(*, errors: Iterable[Exception]) -> None:
    open_alerts = InMemoryOpenAlertStore()
    search = _TimedJob("search 'keroro' amuled kad", wait_seconds=10.0, errors=errors)

    await _supervise_until(
        search,
        seconds=35.0,
        node_health=_health_keeping(open_alerts),
    )

    assert search.iterations == [10.0, 20.0, 30.0]
    assert _opened(open_alerts) == []


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_iterations_cut_at_their_time_limit_are_bugs_three_in_a_row_opening_their_alert() -> (
    None
):
    open_alerts = InMemoryOpenAlertStore()
    hung = _HungJob()
    third_cut = 3 * 30.0 + 2 * _AFTER_A_BUG

    await _supervise_until(
        hung,
        seconds=third_cut + 1.0,
        time_limit=timedelta(seconds=30),
        node_health=_health_keeping(open_alerts),
    )

    assert hung.cut_at == [30.0, 30.0 + _AFTER_A_BUG + 30.0, third_cut]
    assert _opened(open_alerts) == [(_bugs_alert("hung job"), third_cut)]


@pytest.mark.virtual_time
@pytest.mark.asyncio
async def test_two_jobs_cut_at_each_iteration_between_two_healthy_ones_open_their_alerts() -> None:
    open_alerts = InMemoryOpenAlertStore()
    status = _TimedJob("status reading amuled", wait_seconds=60.0)
    kad = _TimedJob("search 'keroro' amuled kad", wait_seconds=300.0)
    ed2k = [_HungJob(f"search '{keyword}' amuled ed2k") for keyword in ("keroro", "titar")]
    third_cut = 3 * 2400.0 + 2 * _AFTER_A_BUG

    await _supervise_until(
        status,
        kad,
        *_supervised(*ed2k, time_limit=timedelta(seconds=2400)),
        seconds=third_cut + 1.0,
        node_health=_health_keeping(open_alerts),
    )

    # Each job judged on its own iterations: the healthy ones, every minute, hide none of the cuts.
    assert [search.cut_at for search in ed2k] == [[2400.0, 4860.0, third_cut]] * 2
    assert set(_opened(open_alerts)) == {
        (_bugs_alert(f"search '{keyword}' amuled ed2k"), third_cut)
        for keyword in ("keroro", "titar")
    }


@pytest.mark.asyncio
async def test_a_stop_without_a_signal_cancels_every_job() -> None:
    events: list[str] = []
    shutdown_request = FakeShutdownRequestStore()
    search, status = _BlockedJob("search", events=events), _BlockedJob("status", events=events)
    supervision = asyncio.create_task(_supervise(shutdown_request, *_supervised(search, status)))
    await asyncio.wait_for(search.started.wait(), _START_BOUND_SECONDS)
    await asyncio.wait_for(status.started.wait(), _START_BOUND_SECONDS)

    # As the webui's restart button does: no signal involved.
    shutdown_request.set_shutdown_requested()
    await asyncio.wait_for(supervision, 1.0)

    assert sorted(events) == ["search cancelled", "status cancelled"]


@pytest.mark.asyncio
async def test_a_wait_that_raises_escapes_as_an_exception_group() -> None:
    events: list[str] = []
    status = _BlockedJob("status", events=events)

    supervision = _supervise(
        FakeShutdownRequestStore(), *_supervised(status, _JobWhoseWaitRaises())
    )

    with pytest.RaisesGroup(pytest.RaisesExc(ValueError, match="a wait raised")):
        await asyncio.wait_for(supervision, 1.0)

    assert events == ["status cancelled"]


@pytest.mark.asyncio
async def test_a_shutdown_requested_before_the_start_starts_no_iteration() -> None:
    shutdown_request = FakeShutdownRequestStore()
    shutdown_request.set_shutdown_requested()
    status = _BlockedJob("status", events=[])

    await asyncio.wait_for(_supervise(shutdown_request, *_supervised(status)), 1)

    assert not status.started.is_set()


@pytest.mark.asyncio
async def test_a_shutdown_requested_during_an_iteration_lets_that_job_take_no_other() -> None:
    job = _JobStoppingTheNode()

    await asyncio.wait_for(_supervise(job.shutdown_request, *_supervised(job)), 1)

    assert job.iterations == 1
