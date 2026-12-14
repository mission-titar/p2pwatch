"""A download's lifecycle on the crawler side: ``queued`` → ``downloading`` → ``completed``, or
``failed``, or ``abandoned`` by the operator; the disk floor sums the client's list, whatever
the states."""

from enum import StrEnum


class DownloadState(StrEnum):
    """A download's lifecycle on the crawler side (closed enum, spec §7)."""

    QUEUED = "queued"
    DOWNLOADING = "downloading"
    COMPLETED = "completed"
    FAILED = "failed"
    ABANDONED = "abandoned"


class WaitingReason(StrEnum):
    """Why a download waits, shown to the operator: waiting is never failing."""

    DISK_FULL = "disk_full"
    PAUSED = "paused"
    STOPPED = "stopped"  # aMule's stop, whatever its cause, a failed completion included
    LOCAL_PROCESSING = "local_processing"
    NO_SOURCE = "no_source"
    REMOTE_QUEUE = "remote_queue"


class FailureReason(StrEnum):
    """Why a download failed: ``ERROR`` is the client's, ``REJECTED`` and ``LOST`` the core's."""

    ERROR = "error"
    REJECTED = "rejected"
    LOST = "lost"
