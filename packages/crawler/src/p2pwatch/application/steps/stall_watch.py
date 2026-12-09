"""``StallWatch``: looks every interval whether each of one client's watched activities made
progress within its stall delay, such as the crawl on amuled's kad within 15 minutes."""

from collections.abc import Sequence
from datetime import timedelta

from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.steps.activity_progress import ActivityProgress
from p2pwatch.application.steps.job import Job
from p2pwatch.application.steps.node_health import NodeHealth
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.observability.events import ProgressStalledAlert, ProgressStalledAlertEnded
from p2pwatch.domain.watched_activity import WatchedActivity


class StallWatch(Job):
    """Looks every ``look_interval``, a minute by default, at each of one client's watched
    activities: one without progress for ``no_progress_alert_after``, 15 minutes by default, has
    its stall alert opened through the node's health, ended once it moves."""

    def __init__(
        self,
        *,
        client_name: ClientName,
        watched: Sequence[WatchedActivity],
        activity_progress: ActivityProgress,
        node_health: NodeHealth,
        monotonic_clock: MonotonicClock,
        node_id: NodeId,
        look_interval: timedelta,
        no_progress_alert_after: timedelta,
    ) -> None:
        self._client_name = client_name
        self._look_interval = look_interval
        self._no_progress_alert_after = no_progress_alert_after
        self._watched = tuple(watched)
        self._activity_progress = activity_progress
        self._node_health = node_health
        self._monotonic_clock = monotonic_clock
        self._node_id = node_id
        self._looked = False

    def __str__(self) -> str:
        return f"stall watch {self._client_name}"

    async def wait_for_next_iteration(self) -> None:
        """Waits the interval between two looks; the first waits nothing, so the count starts
        with the supervision."""
        if self._looked:
            await self._monotonic_clock.sleep(self._look_interval)

    async def run_once(self) -> None:
        """Opens the stall alert of each watched activity without progress for
        ``no_progress_alert_after``, ends that of each other."""
        self._looked = True
        self._activity_progress.start_watching()
        for activity in self._watched:
            alert = self._stall_alert(activity)
            if (
                self._activity_progress.time_without_progress(activity)
                >= self._no_progress_alert_after
            ):
                await self._node_health.open_alert(alert)
            else:
                await self._node_health.end_alert(alert)

    def _stall_alert(self, activity: WatchedActivity) -> HealthAlert:
        return HealthAlert(
            when_failing=ProgressStalledAlert(
                activity=activity,
                stalled_for_seconds=self._no_progress_alert_after.total_seconds(),
                node_id=self._node_id,
            ),
            when_healthy_again=ProgressStalledAlertEnded(activity=activity, node_id=self._node_id),
        )
