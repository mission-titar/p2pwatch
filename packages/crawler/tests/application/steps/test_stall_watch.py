"""The stall watch: every interval, each watched activity without progress for its stall delay,
15 minutes by default, has its alert opened, ended once it moves again."""

import dataclasses
from collections.abc import Mapping
from datetime import timedelta

import pytest

from p2pwatch.application.steps.activity_progress import ActivityProgress
from p2pwatch.application.steps.stall_watch import StallWatch
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.observability.events import (
    Event,
    ProgressStalledAlert,
    ProgressStalledAlertEnded,
)
from p2pwatch.domain.watched_activity import WatchedActivity, WatchedCrawl, WatchedDownloads
from tests.fakes.adapters.driven.fake_event_dispatcher import FakeEventDispatcher
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.application.steps.node_health import build_node_health

pytestmark = pytest.mark.asyncio

_AMULED = ClientName("amuled")
_NODE_ID = NodeId("n1")
_ED2K = WatchedCrawl(client_name=_AMULED, channel=Channel("ed2k"))
_KAD = WatchedCrawl(client_name=_AMULED, channel=Channel("kad"))
_KAD_STALLED = ProgressStalledAlert(activity=_KAD, stalled_for_seconds=900.0, node_id=_NODE_ID)
_KAD_MOVING_AGAIN = ProgressStalledAlertEnded(activity=_KAD, node_id=_NODE_ID)
_DOWNLOADS = WatchedDownloads(client_name=_AMULED)
_DOWNLOADS_STALLED = ProgressStalledAlert(
    activity=_DOWNLOADS, stalled_for_seconds=900.0, node_id=_NODE_ID
)
_DOWNLOADS_MOVING_AGAIN = ProgressStalledAlertEnded(activity=_DOWNLOADS, node_id=_NODE_ID)


class _Watch:
    """A stall watch over amuled's two channels and its downloads, on one fake timeline, and the
    alerts it sends."""

    def __init__(
        self,
        *,
        look_interval: timedelta = timedelta(minutes=1),
        no_progress_alert_after: timedelta = timedelta(minutes=15),
    ) -> None:
        self.time = FakeTime()
        self._progress = ActivityProgress(monotonic_clock=self.time.monotonic)
        self._dispatch = FakeEventDispatcher()
        self.watch = StallWatch(
            client_name=_AMULED,
            watched=[_ED2K, _KAD, _DOWNLOADS],
            activity_progress=self._progress,
            node_health=build_node_health(event_dispatcher=self._dispatch),
            monotonic_clock=self.time.monotonic,
            node_id=_NODE_ID,
            look_interval=look_interval,
            no_progress_alert_after=no_progress_alert_after,
        )

    async def alerts_over(
        self, *, minutes: int, moving_from: Mapping[WatchedActivity, int]
    ) -> list[tuple[int, Event]]:
        """Each alert and the minute it is dispatched at, over the watch's iterations for
        ``minutes``, each activity of ``moving_from`` progressing before each iteration from its
        minute on."""
        start, alerts = self.time.monotonic.now(), list[tuple[int, Event]]()
        while True:
            await self.watch.wait_for_next_iteration()
            elapsed = self.time.monotonic.now() - start
            if elapsed > timedelta(minutes=minutes):
                return alerts
            minute = elapsed // timedelta(minutes=1)
            for activity, from_minute in moving_from.items():
                if minute >= from_minute:
                    self._progress.record_progress(activity)
            dispatched = len(self._dispatch.events)
            await self.watch.run_once()
            alerts += [(minute, alert) for alert in self._dispatch.events[dispatched:]]


async def test_kad_searches_never_completing_alert_at_15_min_once_until_one_completes() -> None:
    alerts = await _Watch().alerts_over(minutes=20, moving_from={_ED2K: 0, _KAD: 17, _DOWNLOADS: 0})

    assert alerts == [(15, _KAD_STALLED), (17, _KAD_MOVING_AGAIN)]


async def test_the_downloads_and_kad_stalling_together_each_alert_and_end_on_their_own() -> None:
    alerts = await _Watch().alerts_over(
        minutes=20, moving_from={_ED2K: 0, _KAD: 17, _DOWNLOADS: 16}
    )

    assert alerts == [
        (15, _KAD_STALLED),
        (15, _DOWNLOADS_STALLED),
        (16, _DOWNLOADS_MOVING_AGAIN),
        (17, _KAD_MOVING_AGAIN),
    ]


async def test_a_stall_delay_of_2_min_alerts_kad_at_2_min_looked_at_every_2_s() -> None:
    watch = _Watch(look_interval=timedelta(seconds=2), no_progress_alert_after=timedelta(minutes=2))

    alerts = await watch.alerts_over(minutes=3, moving_from={_ED2K: 0, _KAD: 3, _DOWNLOADS: 0})

    assert alerts == [
        (2, dataclasses.replace(_KAD_STALLED, stalled_for_seconds=120.0)),
        (3, _KAD_MOVING_AGAIN),
    ]
    assert set(watch.time.sleeps) == {timedelta(seconds=2)}


async def test_its_first_look_waits_nothing_and_each_next_a_minute() -> None:
    watch = _Watch()

    for _ in range(3):
        await watch.watch.wait_for_next_iteration()
        await watch.watch.run_once()

    assert watch.time.sleeps == [timedelta(minutes=1)] * 2


async def test_the_log_names_it_after_its_client() -> None:
    assert str(_Watch().watch) == "stall watch amuled"
