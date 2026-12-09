"""``Job``: a task the node repeats, such as reading aMule's status every minute, with its time
limit."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta


class Job(ABC):
    """A task the node repeats: a wait, then an iteration, again; the first iteration waits too,
    each job computing its wait from its own state. The supervisor takes the iterations."""

    @abstractmethod
    def __str__(self) -> str:
        """The job as the log names it, such as ``status reading amuled``."""

    @abstractmethod
    async def wait_for_next_iteration(self) -> None:
        """Returns once the next iteration may start, at once if it already may."""

    @abstractmethod
    async def run_once(self) -> None:
        """Takes one iteration, such as one reading of aMule's status."""


@dataclass(frozen=True, kw_only=True)
class SupervisedJob:
    """A job and its time limit, such as a search and its 25 min: the supervisor cuts an iteration
    still running at its limit."""

    job: Job
    time_limit: timedelta
