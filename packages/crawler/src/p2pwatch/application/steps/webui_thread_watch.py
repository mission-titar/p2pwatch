"""``WebuiThreadWatch``: looks every minute whether the webui's thread still runs."""

from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.webui_thread import WebuiThread
from p2pwatch.application.steps.job import Job

_WATCH_PERIOD = timedelta(minutes=1)


class WebuiThreadEndedError(Exception):
    """The webui's thread had ended while the node runs, and was relaunched: a bug, since it
    serves until the shutdown."""


class WebuiThreadWatch(Job):
    """Looks every minute whether the webui's thread still runs, from a minute after the start; one
    ended is relaunched, then a bug, so a thread ending at each relaunch opens the watch's alert."""

    def __init__(
        self,
        *,
        webui_thread: WebuiThread,
        monotonic_clock: MonotonicClock,
    ) -> None:
        self._webui_thread = webui_thread
        self._monotonic_clock = monotonic_clock

    def __str__(self) -> str:
        return "webui thread watch"

    async def wait_for_next_iteration(self) -> None:
        await self._monotonic_clock.sleep(_WATCH_PERIOD)

    async def run_once(self) -> None:
        if self._webui_thread.is_alive():
            return
        await self._webui_thread.relaunch()
        raise WebuiThreadEndedError("the webui's thread had ended: relaunched")
