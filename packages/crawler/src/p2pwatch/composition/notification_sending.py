"""The notifier's works as the node builds them: one per service, sending the outbox's
notifications through the notifier."""

from collections.abc import Sequence
from datetime import timedelta

from p2pwatch.application.steps.notification_sender import NotificationSender
from p2pwatch.application.steps.work import SupervisedWork
from p2pwatch.composition.work_time_limits import TIME_LIMIT_MARGIN


def notification_sending(
    senders: Sequence[NotificationSender], *, notification_timeout_seconds: float
) -> Sequence[SupervisedWork]:
    """The turns of each of ``senders``, one per service, such as ``notification sending discord
    community``, each a work of its own, so that a service that never answers holds no other."""
    # One send per turn: its timeout, then the margin.
    time_limit = timedelta(seconds=notification_timeout_seconds) + TIME_LIMIT_MARGIN
    return [SupervisedWork(work=sender, time_limit=time_limit) for sender in senders]
