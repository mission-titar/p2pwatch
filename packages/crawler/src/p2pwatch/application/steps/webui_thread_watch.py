"""``WebuiThreadWatch``: looks every minute whether the webui's thread still runs."""

from datetime import timedelta
from typing import Protocol

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.steps.job import Job

_WATCH_PERIOD = timedelta(minutes=1)


# Whether the webui's thread still runs, such as ``ServedWebui.is_alive``.
class WebuiThreadAlive(Protocol):
    def __call__(self) -> bool: ...


# Serves the webui on a thread built anew, such as ``ServedWebui.relaunch``.
class WebuiRelaunch(Protocol):
    async def __call__(self) -> None: ...


class WebuiThreadEndedError(Exception):
    """The webui's thread had ended while the node runs, and was relaunched: a bug, since it
    serves until the shutdown."""


class WebuiThreadWatch(Job):
    """Looks every minute whether the webui's thread still runs, from a minute after the start; one
    ended is relaunched, then a bug, so a thread ending at each relaunch opens the watch's alert."""

    def __init__(
        self,
        *,
        thread_alive: WebuiThreadAlive,
        relaunch: WebuiRelaunch,
        monotonic_clock: MonotonicClock,
    ) -> None:
        self._thread_alive = thread_alive
        self._relaunch = relaunch
        self._monotonic_clock = monotonic_clock

    def __str__(self) -> str:
        return "webui thread watch"

    async def wait_for_next_iteration(self) -> None:
        await self._monotonic_clock.sleep(_WATCH_PERIOD)

    async def run_once(self) -> None:
        if self._thread_alive():
            return
        await self._relaunch()
        raise WebuiThreadEndedError("the webui's thread had ended: relaunched")
