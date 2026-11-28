"""``FunctionProgress``: each watched function's latest progress, such as the latest search that
moved the crawl on amuled's kad."""

from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.watched_function import WatchedFunction


class FunctionProgress:
    """Each watched function's latest progress on the monotonic clock, built once per client so
    that a client built anew counts on from where the old one left."""

    def __init__(self, *, monotonic_clock: MonotonicClock) -> None:
        self._monotonic_clock = monotonic_clock
        self._latest: dict[WatchedFunction, MonotonicInstant] = {}
        self._watched_since: MonotonicInstant | None = None

    def start_watching(self) -> None:
        """Counts the time without progress from now, at the stall watch's first look: the start
        before it, a reevaluation included, is no stall. A watch built anew keeps the first."""
        if self._watched_since is None:
            self._watched_since = self._monotonic_clock.now()

    def record_progress(self, function: WatchedFunction) -> None:
        """Records that ``function`` progressed now, such as the crawl on Kad at a search's end."""
        self._latest[function] = self._monotonic_clock.now()

    def time_without_progress(self, function: WatchedFunction) -> timedelta:
        """How long ``function`` has made no progress, counted from the watch's start at the
        latest; none before it, a reading moving nothing."""
        since = self._latest.get(function, self._watched_since)
        if since is None:
            return timedelta(0)
        return self._monotonic_clock.now() - since
