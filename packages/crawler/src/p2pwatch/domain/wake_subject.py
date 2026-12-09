"""``WakeSubject``: what a ``Waker`` wakes, one member per job that waits on a wake."""

from enum import Enum, auto


class WakeSubject(Enum):
    """The job a ``wake`` resumes."""

    DOWNLOAD = auto()
    NOTIFICATION = auto()  # the notifier's job, once a notification is left in the outbox
