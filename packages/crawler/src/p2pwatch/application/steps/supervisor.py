"""Runs every task the node repeats, such as the status reading or the webui's thread watch, until
the shutdown is requested, then cancels them all; an iteration that raises or outlasts its time
limit fails alone, the others go on. It judges each job on its own iterations, and opens the alert
of one that keeps meeting bugs."""

import asyncio
from collections.abc import Sequence
from datetime import timedelta
from typing import NoReturn

from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.application.steps.job import Job, SupervisedJob
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.health.health_rule import HealthRule, HealthState
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.observability.events import JobBugsAlert, JobBugsAlertEnded

# A bug that strikes at once would otherwise rerun at full speed, one trace per iteration.
WAIT_AFTER_A_BUG = timedelta(seconds=60)

# One bug now and then fails its iteration alone: three iterations in a row of one job open its
# alert.
BUGS = HealthRule(name="bugs", in_a_row=3)


class IterationTimeoutError(Exception):
    """An iteration still running at its job's time limit, cut by the supervisor: a bug."""


class _JobIterations:
    """Whether each latest iteration of one job met a bug, such as a search's, and their state."""

    def __init__(self) -> None:
        self.bugs = HealthState.HEALTHY
        self._latest_met_a_bug: tuple[bool, ...] = ()

    def record(self, *, met_a_bug: bool) -> HealthState:
        """Counts one iteration and returns its bugs' state before it."""
        previous = self.bugs
        self._latest_met_a_bug = (*self._latest_met_a_bug, met_a_bug)[-BUGS.in_a_row :]
        self.bugs = BUGS.state_after(self._latest_met_a_bug, previous=previous)
        return previous


class Supervisor:
    """Takes the iterations of the jobs of its list until the shutdown is requested, each job
    judged on its own iterations."""

    def __init__(
        self,
        *,
        jobs: Sequence[SupervisedJob],
        shutdown_request_reader: ShutdownRequestReader,
        monotonic_clock: MonotonicClock,
        node_health: NodeHealth,
        node_id: NodeId,
        logger: Logger,
    ) -> None:
        self._jobs = tuple(jobs)
        self._shutdown_request_reader = shutdown_request_reader
        self._monotonic_clock = monotonic_clock
        self._node_health = node_health
        self._node_id = node_id
        self._logger = logger

    async def supervise(self) -> None:
        """Takes the iterations of the jobs of its list until the shutdown is requested, then
        cancels them; a wait's exception escapes in a group."""
        async with asyncio.TaskGroup() as group:
            taking_iterations = [
                group.create_task(self._take_iterations(job)) for job in self._jobs
            ]
            requested = group.create_task(
                self._shutdown_request_reader.wait_until_shutdown_requested()
            )
            # Through asyncio.wait: the jobs see the shutdown a few loop iterations before it.
            await asyncio.wait((requested,))
            # Every job, not only the searches: one asleep in its wait would hold the unwind
            # until the bound fires, and make a clean stop a forced one.
            for task in taking_iterations:
                task.cancel()

    async def _take_iterations(self, supervised: SupervisedJob) -> None:
        iterations = _JobIterations()
        met_a_bug = False
        while True:
            await self._wait(supervised.job, after_a_bug=met_a_bug)
            # The supervision sees a shutdown a few loop iterations after the jobs: no iteration
            # starts then.
            if self._shutdown_request_reader.is_shutdown_requested():
                return
            met_a_bug = await self._take_iteration(supervised)
            previous = iterations.record(met_a_bug=met_a_bug)
            alert_raised = await self._alert_on_bugs(
                supervised.job, previous=previous, current=iterations.bugs
            )
            met_a_bug = met_a_bug or alert_raised

    async def _alert_on_bugs(
        self, job: Job, *, previous: HealthState, current: HealthState
    ) -> bool:
        """Opens the job's alert once its bugs start failing, ends it once healthy again, within
        the iteration's boundary; returns whether that raised, a bug of the iteration."""
        if current is previous:
            return False
        job_name = str(job)
        alert = HealthAlert(
            when_failing=JobBugsAlert(
                job_name=job_name, in_a_row=BUGS.in_a_row, node_id=self._node_id
            ),
            when_healthy_again=JobBugsAlertEnded(
                job_name=job_name, in_a_row=BUGS.in_a_row, node_id=self._node_id
            ),
        )
        try:
            if current is HealthState.FAILING:
                await self._node_health.open_alert(alert)
            else:
                await self._node_health.end_alert(alert)
        except Exception as error:  # the boundary of an iteration, its alert included
            self._logger.exception("bug in %s", job, error=error)
            return True
        return False

    async def _wait(self, job: Job, *, after_a_bug: bool) -> None:
        """The job's own wait; after a bug, the later of it and ``WAIT_AFTER_A_BUG``."""
        if not after_a_bug:
            await job.wait_for_next_iteration()
            return
        async with asyncio.TaskGroup() as group:
            group.create_task(job.wait_for_next_iteration())
            group.create_task(self._monotonic_clock.sleep(WAIT_AFTER_A_BUG))

    async def _take_iteration(self, supervised: SupervisedJob) -> bool:
        """Takes one iteration of the job and returns whether it met a bug."""
        job = supervised.job
        try:
            await self._within_time_limit(supervised)
        except ExpectedError as error:  # aMule down, a search refused: no bug
            self._logger.warning("%s: %s", job, error)
        except IterationTimeoutError:
            # No trace: it would show where the cut landed, not why the iteration was slow.
            seconds = supervised.time_limit.total_seconds()
            self._logger.error("%s: past its time limit of %g s", job, seconds)
            return True
        except Exception as error:  # the boundary of an iteration, by design
            self._logger.exception("bug in %s", job, error=error)
            return True
        return False

    async def _within_time_limit(self, supervised: SupervisedJob) -> None:
        """Takes the job's iteration, cancelled past its time limit and raised as
        ``IterationTimeoutError``; its end always suspends, so an iteration that never awaits still
        lets the other jobs run."""
        raised: Exception | None = None
        try:
            async with asyncio.TaskGroup() as race:
                expiry = race.create_task(self._expire(supervised.time_limit))
                try:
                    await supervised.job.run_once()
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
        raise IterationTimeoutError
