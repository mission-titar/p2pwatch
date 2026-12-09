"""``ActivityProgress``: each watched activity's latest progress, such as the latest search that
moved the crawl on amuled's kad."""

from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.watched_activity import WatchedActivity


class ActivityProgress:
    """Each watched activity's latest progress on the monotonic clock, one per client: its
    searches and downloads record it, its stall watch reads it."""

    def __init__(self, *, monotonic_clock: MonotonicClock) -> None:
        self._monotonic_clock = monotonic_clock
        self._latest: dict[WatchedActivity, MonotonicInstant] = {}
        self._watched_since: MonotonicInstant | None = None

    def start_watching(self) -> None:
        """Counts the time without progress from now, at the stall watch's first look: the start
        before it, a reevaluation included, is no stall. Each later look keeps the first."""
        if self._watched_since is None:
            self._watched_since = self._monotonic_clock.now()

    def record_progress(self, activity: WatchedActivity) -> None:
        """Records that ``activity`` progressed now, such as the crawl on Kad at a search's end."""
        self._latest[activity] = self._monotonic_clock.now()

    def time_without_progress(self, activity: WatchedActivity) -> timedelta:
        """How long ``activity`` has made no progress, counted from the watch's start at the
        latest; none before it, a reading moving nothing."""
        since = self._latest.get(activity, self._watched_since)
        if since is None:
            return timedelta(0)
        return self._monotonic_clock.now() - since
