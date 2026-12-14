"""The operator's actions on a tracked download, such as a retry of one aMule rejected, an abandon
of one downloading or a resume of one stopped, and the rule of which downloads each applies to."""

from dataclasses import dataclass
from enum import StrEnum

from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.identifiers import FileId


class DownloadActionKind(StrEnum):
    """What the operator asks of a download from the Node page."""

    RETRY = "retry"
    ABANDON = "abandon"
    RESUME = "resume"


@dataclass(kw_only=True, frozen=True)
class DownloadAction:
    """An action on the download of ``file_id``, as the webui's route carries it."""

    file_id: FileId
    kind: DownloadActionKind


def can_retry(state: DownloadState, *, failure_reason: FailureReason | None) -> bool:
    """Whether a retry applies to a download in ``state``: one abandoned, or failed as
    ``rejected`` or ``lost``."""
    if state is DownloadState.ABANDONED:
        return True
    return state is DownloadState.FAILED and failure_reason in {
        FailureReason.REJECTED,
        FailureReason.LOST,
    }


def can_abandon(state: DownloadState) -> bool:
    """Whether an abandon applies to a download in ``state``: one queued or downloading."""
    return state in {DownloadState.QUEUED, DownloadState.DOWNLOADING}


def can_resume(state: DownloadState, *, waiting_reason: WaitingReason | None) -> bool:
    """Whether a resume applies to a download in ``state``: one downloading, waiting ``stopped``
    or ``paused``, whatever stopped it in aMule."""
    return state is DownloadState.DOWNLOADING and waiting_reason in {
        WaitingReason.STOPPED,
        WaitingReason.PAUSED,
    }
