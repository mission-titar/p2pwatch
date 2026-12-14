from datetime import UTC, datetime

import pytest

from p2pwatch.adapters.driven.asyncio_download_action_store import AsyncioDownloadActionStore
from p2pwatch.application.steps.download_action_applier import DownloadActionApplier
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.download.states import DownloadState, FailureReason
from p2pwatch.domain.matching.identifiers import TargetId
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_tracked_download_store import FakeTrackedDownloadStore
from tests.support.application.steps.download_cycle import HASH_A, HASH_B, key

_QUEUED_AT = datetime(2026, 12, 14, tzinfo=UTC)


def _retry(hash_hex: str) -> DownloadAction:
    return DownloadAction(file_id=key(hash_hex).file_id, kind=DownloadActionKind.RETRY)


def _track(
    tracked_download_store: FakeTrackedDownloadStore,
    *,
    hash_hex: str,
    state: DownloadState,
    failure_reason: FailureReason | None = None,
) -> None:
    """Tracks ``hash_hex``'s download in ``state``, as the round's steps leave it."""
    tracked_download_store.record_queued(
        key(hash_hex), target_id=TargetId("062A"), queued_at=_QUEUED_AT
    )
    match state:
        case DownloadState.COMPLETED:
            tracked_download_store.set_completed(key(hash_hex), completed_at=_QUEUED_AT)
        case DownloadState.DOWNLOADING | DownloadState.FAILED:
            tracked_download_store.set_state(
                key(hash_hex), state=state, failure_reason=failure_reason
            )
        case DownloadState.QUEUED:
            pass


def _applier(
    *,
    download_action_store: AsyncioDownloadActionStore,
    tracked_download_store: FakeTrackedDownloadStore,
    logger: FakeLogger,
) -> DownloadActionApplier:
    return DownloadActionApplier(
        download_action_reader=download_action_store,
        download_action_writer=download_action_store,
        tracked_download_reader=tracked_download_store,
        tracked_download_writer=tracked_download_store,
        logger=logger,
    )


@pytest.mark.parametrize("failure_reason", [FailureReason.REJECTED, FailureReason.LOST], ids=str)
def test_a_retry_of_a_download_failed_as_rejected_or_lost_untracks_it_and_is_taken(
    failure_reason: FailureReason,
) -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore()
    _track(
        tracked_download_store,
        hash_hex=HASH_A,
        state=DownloadState.FAILED,
        failure_reason=failure_reason,
    )
    _track(tracked_download_store, hash_hex=HASH_B, state=DownloadState.DOWNLOADING)
    download_action_store.record_action(_retry(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
    )

    taken = applier.apply_pending_actions()

    assert (taken, download_action_store.read_pending_actions()) == (True, ())
    assert tracked_download_store.read_tracked_states() == {key(HASH_B): DownloadState.DOWNLOADING}
    assert logger.lines == [
        LoggedLine(
            level="info",
            message=f"retry of file={HASH_A}: its download failed as {failure_reason} is no"
            " longer tracked, the file is decided again",
        )
    ]


@pytest.mark.parametrize(
    ("state", "failure_reason", "described"),
    [
        (DownloadState.FAILED, FailureReason.ERROR, "failed as error"),
        (DownloadState.COMPLETED, None, "completed"),
        (DownloadState.QUEUED, None, "queued"),
        (DownloadState.DOWNLOADING, None, "downloading"),
    ],
    ids=["failed-as-error", "completed", "queued", "downloading"],
)
def test_a_retry_of_a_download_the_rule_refuses_changes_nothing_and_is_taken(
    *, state: DownloadState, failure_reason: FailureReason | None, described: str
) -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore()
    _track(tracked_download_store, hash_hex=HASH_A, state=state, failure_reason=failure_reason)
    download_action_store.record_action(_retry(HASH_A))
    before = tracked_download_store.read_tracked_download(key(HASH_A).file_id)
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
    )

    taken = applier.apply_pending_actions()

    assert (taken, download_action_store.read_pending_actions()) == (True, ())
    assert tracked_download_store.read_tracked_download(key(HASH_A).file_id) == before
    assert logger.lines == [
        LoggedLine(
            level="warning",
            message=f"retry of file={HASH_A} not applied: its download is {described}",
        )
    ]


def test_a_retry_of_a_file_not_tracked_changes_nothing_and_is_taken() -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore()
    _track(tracked_download_store, hash_hex=HASH_B, state=DownloadState.QUEUED)
    download_action_store.record_action(_retry(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
    )

    taken = applier.apply_pending_actions()

    assert (taken, download_action_store.read_pending_actions()) == (True, ())
    assert tracked_download_store.read_tracked_states() == {key(HASH_B): DownloadState.QUEUED}
    assert logger.lines == [
        LoggedLine(
            level="warning",
            message=f"retry of file id {key(HASH_A).file_id.hex()} not applied: no download"
            " tracked",
        )
    ]


def test_a_store_failure_leaves_its_retry_pending_the_others_applied() -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore(fail_set_untracked_for={HASH_A})
    for hash_hex in (HASH_A, HASH_B):
        _track(
            tracked_download_store,
            hash_hex=hash_hex,
            state=DownloadState.FAILED,
            failure_reason=FailureReason.REJECTED,
        )
        download_action_store.record_action(_retry(hash_hex))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
    )

    taken = applier.apply_pending_actions()

    assert (taken, download_action_store.read_pending_actions()) == (False, (_retry(HASH_A),))
    assert tracked_download_store.read_tracked_states() == {key(HASH_A): DownloadState.FAILED}
    assert logger.lines[0] == LoggedLine(
        level="error",
        message=f"retry of file id {key(HASH_A).file_id.hex()}: store failure"
        f" (set_untracked({HASH_A}) failed), left pending for the next round",
    )
