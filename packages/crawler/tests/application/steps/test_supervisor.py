"""The supervisor takes each work's turns, each after its wait, until the shutdown is requested,
whoever asks for it, then cancels every work.

A turn that raises fails alone: an expected error is one warning line, any other exception is a
bug, logged with its trace, and its work's next turn comes at least 60 s later. A turn still
running at its work's time limit is cut, and counts as a bug of its work, three in a row
opening its alert, which three turns in a row without a bug end, every other work going on. The
timed tests share one simulated time, on the virtual-time loop.
"""

import asyncio
import itertools
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.supervisor import WAIT_AFTER_A_BUG, Supervisor
from p2pwatch.application.steps.work import SupervisedWork, Work
from p2pwatch.domain.client_errors import SearchFailedError
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import Event, WorkBugsAlert, WorkBugsAlertEnded
from tests.fakes.adapters.driven.fake_blocking_monotonic_clock import FakeBlockingMonotonicClock
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_loop_monotonic_clock import FakeLoopMonotonicClock
from tests.fakes.adapters.driven.fake_loop_wall_clock import FakeLoopWallClock
from tests.fakes.adapters.driven.fake_run_state_store import FakeRunStateStore
from tests.support.application.steps.node_health import build_node_health
from tests.support.virtual_time import EPOCH, VirtualLoop

# Every wait on a work's start is bounded: a work that never starts would hang the test.
_START_BOUND_SECONDS = 1.0
_AFTER_A_BUG = WAIT_AFTER_A_BUG.total_seconds()
# Longer than any of these tests: a turn is cut only where a test sets a shorter limit.
_DAY = timedelta(days=1)


class _CountedWork(Work):
    """Notes each wait and each turn, neither of which suspends; its last turn requests the
    shutdown."""

    def __init__(self, *, turns: int) -> None:
        self.calls: list[str] = []
        self.run_state = FakeRunStateStore()
        self._turns_left = turns

    def __str__(self) -> str:
        return "counted work"

    async def wait_for_next_turn(self) -> None:
        self.calls.append("wait")

    async def run_once(self) -> None:
        self.calls.append("turn")
        self._turns_left -= 1
        if self._turns_left == 0:
            self.run_state.set_shutdown_requested()


class _TimedWork(Work):
    """Waits ``wait_seconds`` before each turn, the first included, and notes when each turn
    starts; each turn raises the next of ``errors``, until they run out."""

    def __init__(self, name: str, *, wait_seconds: float, errors: Iterable[Exception] = ()) -> None:
        self._name = name
        self._wait_seconds = wait_seconds
        self._errors = iter(errors)
        self.turns: list[float] = []

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_turn(self) -> None:
        await asyncio.sleep(self._wait_seconds)  # noqa: TID251

    async def run_once(self) -> None:
        self.turns.append(asyncio.get_running_loop().time())
        error = next(self._errors, None)
        if error is not None:
            raise error


class _WorkRaisingFromAKeyError(Work):
    """Waits a second, then its turn raises a ``RuntimeError`` from the ``KeyError`` it was
    handling, as a mapping bug would."""

    def __init__(self) -> None:
        self.missing = KeyError("channels")

    def __str__(self) -> str:
        return "status reading amuled"

    async def wait_for_next_turn(self) -> None:
        await asyncio.sleep(1.0)  # noqa: TID251

    async def run_once(self) -> None:
        try:
            raise self.missing
        except KeyError as missing:
            raise RuntimeError("a mapping bug") from missing


class _BlockedWork(Work):
    """A work whose first turn never ends on its own; it notes its cancellation in ``events``."""

    def __init__(self, name: str, *, events: list[str]) -> None:
        self._name = name
        self._events = events
        self.started = asyncio.Event()

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_turn(self) -> None:
        """Waits for nothing: the first turn starts at once."""

    async def run_once(self) -> None:
        self.started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self._events.append(f"{self._name} cancelled")
            raise


class _HungWork(Work):
    """A work whose turns never end on their own; it notes when each turn starts and when it is
    cut."""

    def __init__(self, name: str = "hung work") -> None:
        self._name = name
        self.turns: list[float] = []
        self.cut_at: list[float] = []

    def __str__(self) -> str:
        return self._name

    async def wait_for_next_turn(self) -> None:
        """Waits for nothing: each turn starts at once."""

    async def run_once(self) -> None:
        loop = asyncio.get_running_loop()
        self.turns.append(loop.time())
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cut_at.append(loop.time())
            raise


class _WorkWhoseWaitRaises(Work):
    """A work whose wait raises, as a bug in it would."""

    def __str__(self) -> str:
        return "work whose wait raises"

    async def wait_for_next_turn(self) -> None:
        raise ValueError("a wait raised")

    async def run_once(self) -> None:
        """Never reached: its wait raises first."""


class _WorkStoppingTheNode(Work):
    """Requests the shutdown at each turn, as the webui's restart button does; never waits."""

    def __init__(self) -> None:
        self.run_state = FakeRunStateStore()
        self.turns = 0

    def __str__(self) -> str:
        return "work stopping the node"

    async def wait_for_next_turn(self) -> None:
        """Waits for nothing: each turn starts at once."""

    async def run_once(self) -> None:
        self.turns += 1
        self.run_state.set_shutdown_requested()


def _supervised(*works: Work, time_limit: timedelta = _DAY) -> list[SupervisedWork]:
    """Each of ``works`` with ``time_limit``."""
    return [SupervisedWork(work=work, time_limit=time_limit) for work in works]


async def _supervise(
    run_state: FakeRunStateStore,
    /,
    *works: SupervisedWork,
) -> None:
    """Takes the turns of ``works`` until the shutdown is requested through ``run_state``, in the
    tests where no turn meets a bug or its time limit: the clock's sleep never ends."""
    supervisor = Supervisor(
        works=works,
        run_state_reader=run_state,
        monotonic_clock=FakeBlockingMonotonicClock(),
        node_health=build_node_health(),
        node_id=NodeId("n1"),
        logger=FakeLogger(),
    )
    await supervisor.supervise()


def _supervise_until(
    loop: VirtualLoop,
    *works: Work | SupervisedWork,
    seconds: float,
    logger: FakeLogger | None = None,
    time_limit: timedelta = _DAY,
    node_health: NodeHealth | None = None,
) -> None:
    """Takes the turns of ``works`` on ``loop``, each a work alone with ``time_limit``, until the
    shutdown requested at ``seconds``, their alerts opened through ``node_health``."""
    run_state = FakeRunStateStore()
    loop.call_later(seconds, run_state.set_shutdown_requested)
    supervisor = Supervisor(
        works=[
            work
            if isinstance(work, SupervisedWork)
            else _supervised(work, time_limit=time_limit)[0]
            for work in works
        ],
        run_state_reader=run_state,
        monotonic_clock=FakeLoopMonotonicClock(loop),
        node_health=node_health or build_node_health(),
        node_id=NodeId("n1"),
        logger=logger or FakeLogger(),
    )
    loop.run_until_complete(supervisor.supervise())


@pytest.mark.asyncio
async def test_each_turn_comes_after_its_wait_the_first_included() -> None:
    work = _CountedWork(turns=2)

    await asyncio.wait_for(_supervise(work.run_state, *_supervised(work)), 1.0)

    # Its last wait, which never suspends, ends before the supervision cancels it: no turn after.
    assert work.calls == ["wait", "turn", "wait", "turn", "wait"]


@pytest.mark.asyncio
async def test_a_turn_that_never_suspends_still_lets_other_tasks_run_after_it() -> None:
    work = _CountedWork(turns=3)
    supervision = asyncio.create_task(_supervise(work.run_state, *_supervised(work)))

    await asyncio.sleep(0)  # noqa: TID251  # the supervisor starts the work's task
    await asyncio.sleep(0)  # noqa: TID251  # the work takes its first turn, then lets this test run

    assert work.calls == ["wait", "turn"]
    await asyncio.wait_for(supervision, 1.0)


def test_it_takes_the_turns_of_each_work_of_its_list(virtual_loop: VirtualLoop) -> None:
    watch = _TimedWork("webui thread watch", wait_seconds=10.0)
    search = _TimedWork("search 'keroro' amuled kad", wait_seconds=10.0)
    sending = _TimedWork("notification sending discord community", wait_seconds=10.0)

    _supervise_until(virtual_loop, watch, search, sending, seconds=35.0)

    assert watch.turns == search.turns == sending.turns == [10.0, 20.0, 30.0]


def test_an_expected_error_fails_its_turn_alone_in_one_warning_line(
    virtual_loop: VirtualLoop,
) -> None:
    logger = FakeLogger()
    refused = _TimedWork(
        "search 'keroro' amuled kad",
        wait_seconds=10.0,
        errors=itertools.repeat(SearchFailedError("amuled refused the search")),
    )
    searching = _TimedWork("search 'keroro' amuled ed2k", wait_seconds=10.0)

    _supervise_until(virtual_loop, refused, searching, seconds=35.0, logger=logger)

    # Neither waits longer than its own wait: an expected error is no bug.
    assert refused.turns == searching.turns == [10.0, 20.0, 30.0]
    message = "search 'keroro' amuled kad: amuled refused the search"
    assert logger.lines == [LoggedLine(level="warning", message=message)] * 3


def test_a_bug_fails_its_turn_alone_logged_with_its_trace(virtual_loop: VirtualLoop) -> None:
    logger = FakeLogger()
    bug = KeyError("channels")
    broken = _TimedWork("status reading amuled", wait_seconds=1.0, errors=itertools.repeat(bug))
    searching = _TimedWork("search 'keroro' amuled ed2k", wait_seconds=30.0)

    _supervise_until(virtual_loop, broken, searching, seconds=100.0, logger=logger)

    assert searching.turns == [30.0, 60.0, 90.0]
    assert broken.turns == [1.0, 61.0]
    bug_line = LoggedLine(level="error", message="bug in status reading amuled", error=bug)
    assert logger.lines == [bug_line, bug_line]


def test_a_bug_is_logged_with_the_exception_it_was_raised_from(virtual_loop: VirtualLoop) -> None:
    logger = FakeLogger()
    broken = _WorkRaisingFromAKeyError()

    _supervise_until(virtual_loop, broken, seconds=30.0, logger=logger)

    [bug_line] = logger.lines
    assert bug_line.message == "bug in status reading amuled"
    assert bug_line.error is not None
    assert bug_line.error.__cause__ is broken.missing


def test_two_turns_of_a_work_meeting_a_bug_at_once_are_never_closer_than_60_s(
    virtual_loop: VirtualLoop,
) -> None:
    # Its own wait is 1 s: without the 60 s after a bug, its turns would follow each other.
    broken = _TimedWork("broken", wait_seconds=1.0, errors=itertools.repeat(RuntimeError("bug")))

    _supervise_until(virtual_loop, broken, seconds=2.0 + 2 * _AFTER_A_BUG)

    assert broken.turns[:3] == [1.0, 1.0 + _AFTER_A_BUG, 1.0 + 2 * _AFTER_A_BUG]


def test_after_a_bug_a_wait_of_its_own_longer_than_60_s_is_waited_alone(
    virtual_loop: VirtualLoop,
) -> None:
    broken_once = _TimedWork("broken once", wait_seconds=100.0, errors=[RuntimeError("bug")])

    _supervise_until(virtual_loop, broken_once, seconds=250.0)

    # The later of the two waits, never their sum.
    assert broken_once.turns == [100.0, 200.0]


def test_a_turn_still_running_at_its_time_limit_is_cut_as_a_bug_and_its_work_goes_on(
    virtual_loop: VirtualLoop,
) -> None:
    logger = FakeLogger()
    hung = _HungWork()
    stop_at = 2 * (30.0 + _AFTER_A_BUG) + 1.0

    _supervise_until(
        virtual_loop, hung, seconds=stop_at, logger=logger, time_limit=timedelta(seconds=30)
    )

    # Each turn cut at 30 s, then the 60 s after a bug before the next; the last one at the stop.
    assert hung.turns == [0.0, 30.0 + _AFTER_A_BUG, 2 * (30.0 + _AFTER_A_BUG)]
    assert hung.cut_at == [30.0, 30.0 + _AFTER_A_BUG + 30.0, stop_at]
    cut_line = LoggedLine(level="error", message="hung work: past its time limit of 30 s")
    assert logger.lines == [cut_line, cut_line]


def _bugs_alert(work_name: str) -> HealthAlert:
    """The alert of ``work_name``'s bugs, such as a search's, on node ``n1``."""
    return HealthAlert(
        when_failing=WorkBugsAlert(work_name=work_name, in_a_row=3, node_id=NodeId("n1")),
        when_healthy_again=WorkBugsAlertEnded(
            work_name=work_name, in_a_row=3, node_id=NodeId("n1")
        ),
    )


def _health_keeping(open_alerts: InMemoryOpenAlertStore, *, loop: VirtualLoop) -> NodeHealth:
    """The node's health keeping its open alerts in ``open_alerts``, opened at ``loop``'s time."""
    return build_node_health(open_alert_writer=open_alerts, wall_clock=FakeLoopWallClock(loop))


def _opened(open_alerts: InMemoryOpenAlertStore) -> list[tuple[HealthAlert, float]]:
    """Each alert open, and the second it opened at on the virtual-time loop."""
    return [
        (open_alert.alert, (open_alert.opened_at - EPOCH).total_seconds())
        for open_alert in open_alerts.read_open_alerts()
    ]


def test_a_work_meeting_a_bug_at_three_turns_in_a_row_opens_its_alert_the_others_going_on(
    virtual_loop: VirtualLoop,
) -> None:
    open_alerts = InMemoryOpenAlertStore()
    bug = KeyError("results")
    broken = _TimedWork("search 'keroro' amuled ed2k", wait_seconds=10.0, errors=[bug] * 3)
    searching = _TimedWork("search 'keroro' amuled kad", wait_seconds=10.0)

    _supervise_until(
        virtual_loop,
        broken,
        searching,
        seconds=185.0,
        node_health=_health_keeping(open_alerts, loop=virtual_loop),
    )

    # Its third bug, at 130 s, stops no work: the other's turns go on every 10 s.
    assert broken.turns == [10.0, 70.0, 130.0]
    assert searching.turns == [10.0 * turn for turn in range(1, 19)]
    assert _opened(open_alerts) == [(_bugs_alert("search 'keroro' amuled ed2k"), 130.0)]


def test_a_work_meeting_a_bug_at_every_turn_for_an_hour_keeps_its_one_alert_open_all_along(
    virtual_loop: VirtualLoop,
) -> None:
    open_alerts = InMemoryOpenAlertStore()
    bug = KeyError("results")
    broken = _TimedWork(
        "search 'keroro' amuled ed2k", wait_seconds=10.0, errors=itertools.repeat(bug)
    )
    searching = _TimedWork("search 'keroro' amuled kad", wait_seconds=10.0)

    _supervise_until(
        virtual_loop,
        broken,
        searching,
        seconds=3605.0,
        node_health=_health_keeping(open_alerts, loop=virtual_loop),
    )

    assert _opened(open_alerts) == [(_bugs_alert("search 'keroro' amuled ed2k"), 130.0)]
    assert broken.turns == [10.0 + 60.0 * turn for turn in range(60)]
    assert searching.turns == [10.0 * turn for turn in range(1, 361)]


@dataclass(frozen=True, kw_only=True)
class _OpenAlertsRead:
    """Keeps in ``held`` the alerts ``open_alerts`` holds at each call."""

    open_alerts: InMemoryOpenAlertStore
    held: list[list[HealthAlert]]

    def __call__(self) -> None:
        self.held.append([open_alert.alert for open_alert in self.open_alerts.read_open_alerts()])


def _open_at(
    loop: VirtualLoop, *seconds: float, open_alerts: InMemoryOpenAlertStore
) -> list[list[HealthAlert]]:
    """The alerts open at each of ``seconds`` on ``loop``, filled as the loop reaches each."""
    held: list[list[HealthAlert]] = []
    read = _OpenAlertsRead(open_alerts=open_alerts, held=held)
    for at in seconds:
        loop.call_later(at, read)
    return held


def test_the_alert_of_a_work_s_bugs_ends_at_its_third_turn_in_a_row_without_a_bug(
    virtual_loop: VirtualLoop,
) -> None:
    open_alerts = InMemoryOpenAlertStore()
    broken = _TimedWork("status reading amuled", wait_seconds=10.0, errors=[KeyError("ed2k")] * 3)
    held = _open_at(virtual_loop, 205.0, 215.0, open_alerts=open_alerts)

    _supervise_until(
        virtual_loop,
        broken,
        seconds=225.0,
        node_health=_health_keeping(open_alerts, loop=virtual_loop),
    )

    # Its third bug, at 130 s, opens its alert; its turns at 190, 200 and 210 s, each without one.
    assert broken.turns == [10.0, 70.0, 130.0, 190.0, 200.0, 210.0, 220.0]
    assert held == [[_bugs_alert("status reading amuled")], []]


@dataclass(frozen=True, kw_only=True)
class _DispatchRaising:
    """A dispatch raising ``refused`` at each event."""

    refused: Exception

    async def __call__(self, event: Event) -> None:
        raise self.refused


def test_an_opening_of_a_work_s_alert_that_raises_fails_that_turn_alone(
    virtual_loop: VirtualLoop,
) -> None:
    logger = FakeLogger()
    refused = RuntimeError("an alert the outbox cannot hold")
    bug = KeyError("results")
    broken = _TimedWork("search 'keroro' amuled ed2k", wait_seconds=10.0, errors=[bug] * 3)
    searching = _TimedWork("search 'keroro' amuled kad", wait_seconds=10.0)

    _supervise_until(
        virtual_loop,
        broken,
        searching,
        seconds=135.0,
        node_health=build_node_health(dispatch=_DispatchRaising(refused=refused)),
        logger=logger,
    )

    assert searching.turns == [10.0 * turn for turn in range(1, 14)]
    bug_in = "bug in search 'keroro' amuled ed2k"
    assert [line for line in logger.lines if line.message == bug_in] == [
        *[LoggedLine(level="error", message=bug_in, error=bug)] * 3,
        LoggedLine(level="error", message=bug_in, error=refused),
    ]


@dataclass(frozen=True, kw_only=True)
class _DispatchRaisingAtTheEnd:
    """A dispatch raising ``refused`` at the end of a work's bugs alert, at no other event."""

    refused: Exception

    async def __call__(self, event: Event) -> None:
        if isinstance(event, WorkBugsAlertEnded):
            raise self.refused


def test_an_end_of_a_work_s_alert_that_raises_fails_that_turn_alone_its_next_60_s_later(
    virtual_loop: VirtualLoop,
) -> None:
    logger = FakeLogger()
    refused = RuntimeError("an end the outbox cannot hold")
    bug = KeyError("results")
    broken = _TimedWork("search 'keroro' amuled ed2k", wait_seconds=10.0, errors=[bug] * 3)
    searching = _TimedWork("search 'keroro' amuled kad", wait_seconds=10.0)

    _supervise_until(
        virtual_loop,
        broken,
        searching,
        seconds=275.0,
        node_health=build_node_health(dispatch=_DispatchRaisingAtTheEnd(refused=refused)),
        logger=logger,
    )

    # Its third turn without a bug, at 210 s, ends its alert, which raises: the next comes 60 s on.
    assert broken.turns == [10.0, 70.0, 130.0, 190.0, 200.0, 210.0, 270.0]
    assert searching.turns == [10.0 * turn for turn in range(1, 28)]
    bug_in = "bug in search 'keroro' amuled ed2k"
    assert [line for line in logger.lines if line.message == bug_in] == [
        *[LoggedLine(level="error", message=bug_in, error=bug)] * 3,
        LoggedLine(level="error", message=bug_in, error=refused),
    ]


def test_after_a_turn_that_worked_the_work_waits_its_own_wait_alone_again(
    virtual_loop: VirtualLoop,
) -> None:
    broken_once = _TimedWork("broken once", wait_seconds=10.0, errors=[RuntimeError("bug")])

    _supervise_until(virtual_loop, broken_once, seconds=95.0)

    assert broken_once.turns == [
        10.0,
        10.0 + _AFTER_A_BUG,
        20.0 + _AFTER_A_BUG,
        30.0 + _AFTER_A_BUG,
    ]


@pytest.mark.parametrize(
    "errors",
    [(), itertools.repeat(SearchFailedError("amuled refused the search"))],
    ids=["turns that worked", "turns that met an expected error"],
)
def test_turns_without_a_bug_open_no_alert(
    virtual_loop: VirtualLoop, *, errors: Iterable[Exception]
) -> None:
    open_alerts = InMemoryOpenAlertStore()
    search = _TimedWork("search 'keroro' amuled kad", wait_seconds=10.0, errors=errors)

    _supervise_until(
        virtual_loop,
        search,
        seconds=35.0,
        node_health=_health_keeping(open_alerts, loop=virtual_loop),
    )

    assert search.turns == [10.0, 20.0, 30.0]
    assert _opened(open_alerts) == []


def test_turns_cut_at_their_time_limit_count_as_bugs_three_in_a_row_opening_their_alert(
    virtual_loop: VirtualLoop,
) -> None:
    open_alerts = InMemoryOpenAlertStore()
    hung = _HungWork()
    third_cut = 3 * 30.0 + 2 * _AFTER_A_BUG

    _supervise_until(
        virtual_loop,
        hung,
        seconds=third_cut + 1.0,
        time_limit=timedelta(seconds=30),
        node_health=_health_keeping(open_alerts, loop=virtual_loop),
    )

    assert hung.cut_at == [30.0, 30.0 + _AFTER_A_BUG + 30.0, third_cut]
    assert _opened(open_alerts) == [(_bugs_alert("hung work"), third_cut)]


def test_two_works_cut_at_every_turn_between_the_healthy_turns_of_two_others_open_their_alerts(
    virtual_loop: VirtualLoop,
) -> None:
    open_alerts = InMemoryOpenAlertStore()
    status = _TimedWork("status reading amuled", wait_seconds=60.0)
    kad = _TimedWork("search 'keroro' amuled kad", wait_seconds=300.0)
    ed2k = [_HungWork(f"search '{keyword}' amuled ed2k") for keyword in ("keroro", "titar")]
    third_cut = 3 * 2400.0 + 2 * _AFTER_A_BUG

    _supervise_until(
        virtual_loop,
        status,
        kad,
        *_supervised(*ed2k, time_limit=timedelta(seconds=2400)),
        seconds=third_cut + 1.0,
        node_health=_health_keeping(open_alerts, loop=virtual_loop),
    )

    # Each work judged on its own turns: the healthy ones, every minute, hide none of the cuts.
    assert [search.cut_at for search in ed2k] == [[2400.0, 4860.0, third_cut]] * 2
    assert set(_opened(open_alerts)) == {
        (_bugs_alert(f"search '{keyword}' amuled ed2k"), third_cut)
        for keyword in ("keroro", "titar")
    }


@pytest.mark.asyncio
async def test_a_stop_without_a_signal_cancels_every_work() -> None:
    events: list[str] = []
    run_state = FakeRunStateStore()
    search, status = _BlockedWork("search", events=events), _BlockedWork("status", events=events)
    supervision = asyncio.create_task(_supervise(run_state, *_supervised(search, status)))
    await asyncio.wait_for(search.started.wait(), _START_BOUND_SECONDS)
    await asyncio.wait_for(status.started.wait(), _START_BOUND_SECONDS)

    run_state.set_shutdown_requested()  # as the webui's restart button does: no signal involved
    await asyncio.wait_for(supervision, 1.0)

    assert sorted(events) == ["search cancelled", "status cancelled"]


@pytest.mark.asyncio
async def test_a_wait_that_raises_escapes_as_an_exception_group() -> None:
    events: list[str] = []
    status = _BlockedWork("status", events=events)

    supervision = _supervise(FakeRunStateStore(), *_supervised(status, _WorkWhoseWaitRaises()))

    with pytest.RaisesGroup(pytest.RaisesExc(ValueError, match="a wait raised")):
        await asyncio.wait_for(supervision, 1.0)

    assert events == ["status cancelled"]


@pytest.mark.asyncio
async def test_a_shutdown_requested_before_the_start_starts_no_turn() -> None:
    run_state = FakeRunStateStore()
    run_state.set_shutdown_requested()
    status = _BlockedWork("status", events=[])

    await asyncio.wait_for(_supervise(run_state, *_supervised(status)), 1)

    assert not status.started.is_set()


@pytest.mark.asyncio
async def test_a_shutdown_requested_during_a_turn_lets_that_work_take_no_further_turn() -> None:
    work = _WorkStoppingTheNode()

    await asyncio.wait_for(_supervise(work.run_state, *_supervised(work)), 1)

    assert work.turns == 1
