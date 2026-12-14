import pytest

from p2pwatch.domain.download.action import can_abandon, can_retry
from p2pwatch.domain.download.states import DownloadState, FailureReason

_RETRIED = {
    (DownloadState.FAILED, FailureReason.REJECTED),
    (DownloadState.FAILED, FailureReason.LOST),
    *((DownloadState.ABANDONED, failure_reason) for failure_reason in [*FailureReason, None]),
}


# A failure ``error`` is aMule's: it still lists the file, which a retry would not start again.
@pytest.mark.parametrize("failure_reason", [*FailureReason, None], ids=str)
@pytest.mark.parametrize("state", list(DownloadState), ids=str)
def test_a_retry_applies_to_a_download_abandoned_or_failed_as_rejected_or_lost_alone(
    *, state: DownloadState, failure_reason: FailureReason | None
) -> None:
    assert can_retry(state, failure_reason=failure_reason) is ((state, failure_reason) in _RETRIED)


@pytest.mark.parametrize("state", list(DownloadState), ids=str)
def test_an_abandon_applies_to_a_download_queued_or_downloading_alone(
    state: DownloadState,
) -> None:
    assert can_abandon(state) is (state in {DownloadState.QUEUED, DownloadState.DOWNLOADING})
