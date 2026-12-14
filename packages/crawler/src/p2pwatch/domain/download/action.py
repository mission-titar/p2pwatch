"""The operator's actions on a tracked download, such as a retry of one aMule rejected, and the rule
of which downloads each applies to."""

from dataclasses import dataclass
from enum import StrEnum

from p2pwatch.domain.download.states import DownloadState, FailureReason
from p2pwatch.domain.identifiers import FileId


class DownloadActionKind(StrEnum):
    """What the operator asks of a download from the Node page."""

    RETRY = "retry"


@dataclass(kw_only=True, frozen=True)
class DownloadAction:
    """An action on the download of ``file_id``, as the webui's route carries it."""

    file_id: FileId
    kind: DownloadActionKind


def can_retry(state: DownloadState, *, failure_reason: FailureReason | None) -> bool:
    """Whether a retry applies to a download in ``state``: one failed as ``rejected`` or
    ``lost``."""
    return state is DownloadState.FAILED and failure_reason in {
        FailureReason.REJECTED,
        FailureReason.LOST,
    }
