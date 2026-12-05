"""Runs every task the node repeats, such as the status reading or the webui's thread watch, until
the shutdown is requested, then cancels them all; a turn that raises or outlasts its time limit
fails alone, the others go on. It judges each work on its own turns, and opens the alert of one
that keeps meeting bugs."""

import asyncio
from collections.abc import Sequence
from datetime import timedelta
from typing import NoReturn, Protocol

from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.run_state_reader import RunStateReader
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.application.steps.work import SupervisedWork, Work
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule, HealthState
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import WorkBugsAlert, WorkBugsAlertEnded

# A bug that strikes at once would otherwise rerun at full speed, one trace per turn.
WAIT_AFTER_A_BUG = timedelta(seconds=60)

# One bug now and then fails its turn alone: three turns in a row of one work open its alert.
BUGS = HealthRule(name="bugs", in_a_row=3)


class TurnTimeoutError(Exception):
    """A turn still running at its work's time limit, cut by the supervisor: a bug."""


class ShutdownBoundArmer(Protocol):
    def __call__(self) -> None: ...


class _WorkTurns:
    """Whether each latest turn of one work met a bug, such as a search's, and their state."""

    def __init__(self) -> None:
        self.bugs = HealthState.HEALTHY
        self._latest_met_a_bug: tuple[bool, ...] = ()

    def record(self, *, met_a_bug: bool) -> HealthState:
        """Counts one turn and returns its bugs' state before it."""
        previous = self.bugs
        self._latest_met_a_bug = (*self._latest_met_a_bug, met_a_bug)[-BUGS.in_a_row :]
        self.bugs = BUGS.state_after(self._latest_met_a_bug, previous=previous)
        return previous


class Supervisor:
    """Takes the turns of the works of its list until the run state says the shutdown was
    requested, each work judged on its own turns."""

    def __init__(
        self,
        *,
        works: Sequence[SupervisedWork],
        run_state_reader: RunStateReader,
        monotonic_clock: MonotonicClock,
        node_health: NodeHealth,
        node_id: NodeId,
        logger: Logger,
    ) -> None:
        self._works = tuple(works)
        self._run_state_reader = run_state_reader
        self._monotonic_clock = monotonic_clock
        self._node_health = node_health
        self._node_id = node_id
        self._logger = logger

    async def supervise(self, *, arm_shutdown_bound: ShutdownBoundArmer) -> None:
        """Takes the turns of the works of its list until the shutdown is requested, arms the
        bound, then cancels them; a wait's exception escapes in a group."""
        async with asyncio.TaskGroup() as group:
            taking_turns = [group.create_task(self._take_turns(work)) for work in self._works]
            requested = group.create_task(self._run_state_reader.wait_until_shutdown_requested())
            # Through asyncio.wait: the works see the shutdown a few loop turns before it.
            await asyncio.wait((requested,))
            arm_shutdown_bound()
            # Every work, not only the searches: one asleep in its wait would hold the unwind
            # until the bound fires, and turn a clean stop into a forced one.
            for task in taking_turns:
                task.cancel()

    async def _take_turns(self, supervised: SupervisedWork) -> None:
        turns = _WorkTurns()
        met_a_bug = False
        while True:
            await self._wait(supervised.work, after_a_bug=met_a_bug)
            # The supervision sees a shutdown a few loop turns after the works: no turn starts then.
            if self._run_state_reader.is_shutdown_requested():
                return
            met_a_bug = await self._take_turn(supervised)
            previous = turns.record(met_a_bug=met_a_bug)
            alert_raised = await self._alert_on_bugs(
                supervised.work, previous=previous, current=turns.bugs
            )
            met_a_bug = met_a_bug or alert_raised

    async def _alert_on_bugs(
        self, work: Work, *, previous: HealthState, current: HealthState
    ) -> bool:
        """Opens the work's alert once its bugs turn failing, ends it once healthy again, within
        the turn's boundary; returns whether that raised, a bug of the turn."""
        if current is previous:
            return False
        work_name = str(work)
        alert = HealthAlert(
            when_failing=WorkBugsAlert(
                work_name=work_name, in_a_row=BUGS.in_a_row, node_id=self._node_id
            ),
            when_healthy_again=WorkBugsAlertEnded(
                work_name=work_name, in_a_row=BUGS.in_a_row, node_id=self._node_id
            ),
        )
        try:
            if current is HealthState.FAILING:
                await self._node_health.open_alert(alert)
            else:
                await self._node_health.end_alert(alert)
        except Exception as error:  # the boundary of a turn, its alert included
            self._logger.exception("bug in %s", work, error=error)
            return True
        return False

    async def _wait(self, work: Work, *, after_a_bug: bool) -> None:
        """The work's own wait; after a bug, the later of it and ``WAIT_AFTER_A_BUG``."""
        if not after_a_bug:
            await work.wait_for_next_turn()
            return
        async with asyncio.TaskGroup() as group:
            group.create_task(work.wait_for_next_turn())
            group.create_task(self._monotonic_clock.sleep(WAIT_AFTER_A_BUG))

    async def _take_turn(self, supervised: SupervisedWork) -> bool:
        """Takes one turn of the work and returns whether it met a bug."""
        work = supervised.work
        try:
            await self._within_time_limit(supervised)
        except ExpectedError as error:  # aMule down, a search refused: no bug
            self._logger.warning("%s: %s", work, error)
        except TurnTimeoutError:
            # No trace: it would show where the cut landed, not why the turn was slow.
            seconds = supervised.time_limit.total_seconds()
            self._logger.error("%s: past its time limit of %g s", work, seconds)
            return True
        except Exception as error:  # the boundary of a turn, by design
            self._logger.exception("bug in %s", work, error=error)
            return True
        return False

    async def _within_time_limit(self, supervised: SupervisedWork) -> None:
        """Takes the work's turn, cancelled past its time limit and raised as ``TurnTimeoutError``;
        its end always suspends, so a turn that never awaits still lets the other works run."""
        raised: Exception | None = None
        try:
            async with asyncio.TaskGroup() as race:
                expiry = race.create_task(self._expire(supervised.time_limit))
                try:
                    await supervised.work.run_once()
                except Exception as error:  # kept out of the group, which would wrap it
                    raised = error
                finally:
                    expiry.cancel()
        except ExceptionGroup as expired:
            raise expired.exceptions[0] from None
        if raised is not None:
            raise raised

    async def _expire(self, time_limit: timedelta) -> NoReturn:
        await self._monotonic_clock.sleep(time_limit)
        raise TurnTimeoutError
