from datetime import UTC, datetime

import pytest

from p2pwatch.adapters.driven.asyncio_download_action_store import AsyncioDownloadActionStore
from p2pwatch.application.steps.download_action_applier import DownloadActionApplier
from p2pwatch.domain.client_errors import ClientUnreachableError, DownloadRejectedError
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.store_error import StoreError
from tests.fakes.adapters.driven.fake_download_client import FakeDownloadClient
from tests.fakes.adapters.driven.fake_logger import FakeLogger, LoggedLine
from tests.fakes.adapters.driven.fake_tracked_download_store import FakeTrackedDownloadStore
from tests.support.application.steps.download_cycle import HASH_A, HASH_B, HASH_C, key, status

_QUEUED_AT = datetime(2026, 12, 14, tzinfo=UTC)


def _retry(hash_hex: str) -> DownloadAction:
    return DownloadAction(file_id=key(hash_hex).file_id, kind=DownloadActionKind.RETRY)


def _abandon(hash_hex: str) -> DownloadAction:
    return DownloadAction(file_id=key(hash_hex).file_id, kind=DownloadActionKind.ABANDON)


def _resume(hash_hex: str) -> DownloadAction:
    return DownloadAction(file_id=key(hash_hex).file_id, kind=DownloadActionKind.RESUME)


def _track(
    tracked_download_store: FakeTrackedDownloadStore,
    *,
    hash_hex: str,
    state: DownloadState,
    failure_reason: FailureReason | None = None,
    waiting_reason: WaitingReason | None = None,
) -> None:
    """Tracks ``hash_hex``'s download in ``state``, waiting ``waiting_reason``, as the round's
    steps leave it."""
    tracked_download_store.record_queued(
        key(hash_hex), target_id=TargetId("062A"), queued_at=_QUEUED_AT
    )
    match state:
        case DownloadState.COMPLETED:
            tracked_download_store.set_completed(key(hash_hex), completed_at=_QUEUED_AT)
        case DownloadState.DOWNLOADING | DownloadState.FAILED | DownloadState.ABANDONED:
            tracked_download_store.set_state(
                key(hash_hex), state=state, failure_reason=failure_reason
            )
        case DownloadState.QUEUED:
            pass
    tracked_download_store.set_seen([status(hash_hex, waiting=waiting_reason)], seen_at=_QUEUED_AT)


def _applier(
    *,
    download_action_store: AsyncioDownloadActionStore,
    tracked_download_store: FakeTrackedDownloadStore,
    logger: FakeLogger,
    download_client: FakeDownloadClient | None = None,
) -> DownloadActionApplier:
    return DownloadActionApplier(
        download_action_reader=download_action_store,
        download_action_writer=download_action_store,
        tracked_download_reader=tracked_download_store,
        tracked_download_writer=tracked_download_store,
        download_client=download_client or FakeDownloadClient(),
        logger=logger,
    )


@pytest.mark.parametrize(
    ("state", "failure_reason", "described"),
    [
        (DownloadState.FAILED, FailureReason.REJECTED, "failed as rejected"),
        (DownloadState.FAILED, FailureReason.LOST, "failed as lost"),
        (DownloadState.ABANDONED, None, "abandoned"),
    ],
    ids=["failed-as-rejected", "failed-as-lost", "abandoned"],
)
def test_a_retry_of_a_download_abandoned_or_failed_as_rejected_or_lost_untracks_it(
    *, state: DownloadState, failure_reason: FailureReason | None, described: str
) -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore()
    _track(tracked_download_store, hash_hex=HASH_A, state=state, failure_reason=failure_reason)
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
            message=f"retry of file={HASH_A}: its download {described} is no longer tracked,"
            " the file is decided again",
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


@pytest.mark.parametrize("state", [DownloadState.QUEUED, DownloadState.DOWNLOADING], ids=str)
def test_an_abandon_of_a_download_queued_or_downloading_marks_it_abandoned_and_is_taken(
    state: DownloadState,
) -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore()
    _track(tracked_download_store, hash_hex=HASH_A, state=state)
    _track(tracked_download_store, hash_hex=HASH_B, state=DownloadState.DOWNLOADING)
    download_action_store.record_action(_abandon(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
    )

    taken = applier.apply_pending_actions()

    assert (taken, download_action_store.read_pending_actions()) == (True, ())
    assert tracked_download_store.read_tracked_states() == {
        key(HASH_A): DownloadState.ABANDONED,
        key(HASH_B): DownloadState.DOWNLOADING,
    }
    assert logger.lines == [
        LoggedLine(
            level="info",
            message=f"abandon of file={HASH_A}: its download {state} is abandoned, the client"
            " cancels it",
        )
    ]


@pytest.mark.parametrize(
    ("state", "failure_reason", "described"),
    [
        (DownloadState.FAILED, FailureReason.REJECTED, "failed as rejected"),
        (DownloadState.COMPLETED, None, "completed"),
        (DownloadState.ABANDONED, None, "abandoned"),
    ],
    ids=["failed-as-rejected", "completed", "abandoned"],
)
def test_an_abandon_of_a_download_the_rule_refuses_changes_nothing_and_is_taken(
    *, state: DownloadState, failure_reason: FailureReason | None, described: str
) -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    tracked_download_store = FakeTrackedDownloadStore()
    _track(tracked_download_store, hash_hex=HASH_A, state=state, failure_reason=failure_reason)
    download_action_store.record_action(_abandon(HASH_A))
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
            message=f"abandon of file={HASH_A} not applied: its download is {described}",
        )
    ]


def _with_abandoned_a_downloading_b() -> FakeTrackedDownloadStore:
    """A store tracking ``HASH_A``'s and ``HASH_C``'s downloads abandoned, ``HASH_B``'s
    downloading."""
    tracked_download_store = FakeTrackedDownloadStore()
    for hash_hex, state in [
        (HASH_A, DownloadState.ABANDONED),
        (HASH_B, DownloadState.DOWNLOADING),
        (HASH_C, DownloadState.ABANDONED),
    ]:
        _track(tracked_download_store, hash_hex=hash_hex, state=state)
    return tracked_download_store


@pytest.mark.asyncio
async def test_each_abandoned_file_the_client_lists_is_cancelled_the_others_left() -> None:
    download_client, logger = FakeDownloadClient(), FakeLogger()
    applier = _applier(
        download_action_store=AsyncioDownloadActionStore(),
        tracked_download_store=_with_abandoned_a_downloading_b(),
        logger=logger,
        download_client=download_client,
    )

    # HASH_C abandoned and listed completed: on disk, it completes rather than be deleted.
    await applier.cancel_abandoned((status(HASH_A), status(HASH_B), status(HASH_C, completed=True)))

    assert download_client.cancelled == [key(HASH_A)]
    assert logger.lines == [
        LoggedLine(level="info", message=f"file={HASH_A} abandoned: cancelled in the client")
    ]


@pytest.mark.asyncio
async def test_a_cancel_the_client_refuses_is_logged_the_others_cancelled() -> None:
    download_client = FakeDownloadClient(cancel_failures=[DownloadRejectedError("hashing")])
    logger = FakeLogger()
    applier = _applier(
        download_action_store=AsyncioDownloadActionStore(),
        tracked_download_store=_with_abandoned_a_downloading_b(),
        logger=logger,
        download_client=download_client,
    )

    await applier.cancel_abandoned((status(HASH_A), status(HASH_C)))

    assert download_client.cancelled == [key(HASH_C)]
    assert logger.lines[0] == LoggedLine(
        level="warning",
        message=f"cancel of abandoned file={HASH_A} refused by the client (hashing): tried again"
        " at the next round",
    )


@pytest.mark.asyncio
async def test_a_cancel_on_a_client_that_does_not_answer_raises_client_unreachable() -> None:
    applier = _applier(
        download_action_store=AsyncioDownloadActionStore(),
        tracked_download_store=_with_abandoned_a_downloading_b(),
        logger=FakeLogger(),
        download_client=FakeDownloadClient(cancel_failures=[ClientUnreachableError("down")]),
    )

    with pytest.raises(ClientUnreachableError):
        await applier.cancel_abandoned((status(HASH_A),))


@pytest.mark.asyncio
async def test_a_cancel_whose_downloads_cannot_be_read_raises_store_error() -> None:
    download_client = FakeDownloadClient()
    applier = _applier(
        download_action_store=AsyncioDownloadActionStore(),
        tracked_download_store=FakeTrackedDownloadStore(fail_tracked_states=True),
        logger=FakeLogger(),
        download_client=download_client,
    )

    with pytest.raises(StoreError):
        await applier.cancel_abandoned((status(HASH_A),))
    assert download_client.cancelled == []


@pytest.mark.asyncio
@pytest.mark.parametrize("waiting_reason", [WaitingReason.STOPPED, WaitingReason.PAUSED], ids=str)
async def test_a_resume_of_a_download_waiting_stopped_or_paused_is_asked_after_the_snapshot(
    waiting_reason: WaitingReason,
) -> None:
    download_action_store, download_client = AsyncioDownloadActionStore(), FakeDownloadClient()
    tracked_download_store, logger = FakeTrackedDownloadStore(), FakeLogger()
    _track(
        tracked_download_store,
        hash_hex=HASH_A,
        state=DownloadState.DOWNLOADING,
        waiting_reason=waiting_reason,
    )
    download_action_store.record_action(_resume(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
        download_client=download_client,
    )

    taken = applier.apply_pending_actions()
    before_the_snapshot = (taken, download_action_store.read_pending_actions())
    await applier.resume_pending()

    assert before_the_snapshot == (True, (_resume(HASH_A),))
    assert (download_client.resumed, download_action_store.read_pending_actions()) == (
        [key(HASH_A)],
        (),
    )
    assert logger.lines == [
        LoggedLine(
            level="info",
            message=f"resume of file={HASH_A}: the client resumes its download downloading"
            f" waiting {waiting_reason}",
        )
    ]


@pytest.mark.asyncio
async def test_a_resume_the_client_refuses_is_logged_left_pending_then_tried_again() -> None:
    download_action_store, logger = AsyncioDownloadActionStore(), FakeLogger()
    download_client = FakeDownloadClient(resume_failures=[DownloadRejectedError("amuled_rejected")])
    tracked_download_store = FakeTrackedDownloadStore()
    _track(
        tracked_download_store,
        hash_hex=HASH_A,
        state=DownloadState.DOWNLOADING,
        waiting_reason=WaitingReason.STOPPED,
    )
    download_action_store.record_action(_resume(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
        download_client=download_client,
    )

    await applier.resume_pending()
    refused = ([*download_client.resumed], download_action_store.read_pending_actions())
    await applier.resume_pending()

    assert refused == ([], (_resume(HASH_A),))
    assert (download_client.resumed, download_action_store.read_pending_actions()) == (
        [key(HASH_A)],
        (),
    )
    assert logger.lines[0] == LoggedLine(
        level="warning",
        message=f"resume of file id {key(HASH_A).file_id.hex()} refused by the client"
        " (amuled_rejected), left pending for the next round",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state", "failure_reason", "waiting_reason", "described"),
    [
        (DownloadState.DOWNLOADING, None, None, "downloading"),
        (DownloadState.DOWNLOADING, None, WaitingReason.NO_SOURCE, "downloading waiting no_source"),
        (DownloadState.FAILED, FailureReason.ERROR, None, "failed as error"),
    ],
    ids=["downloading", "waiting-no-source", "failed-as-error"],
)
async def test_a_resume_of_a_download_no_longer_stopped_asks_nothing_and_is_taken(
    *,
    state: DownloadState,
    failure_reason: FailureReason | None,
    waiting_reason: WaitingReason | None,
    described: str,
) -> None:
    download_action_store, download_client = AsyncioDownloadActionStore(), FakeDownloadClient()
    tracked_download_store, logger = FakeTrackedDownloadStore(), FakeLogger()
    _track(
        tracked_download_store,
        hash_hex=HASH_A,
        state=state,
        failure_reason=failure_reason,
        waiting_reason=waiting_reason,
    )
    download_action_store.record_action(_resume(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=tracked_download_store,
        logger=logger,
        download_client=download_client,
    )

    await applier.resume_pending()

    assert (download_client.resumed, download_action_store.read_pending_actions()) == ([], ())
    assert logger.lines == [
        LoggedLine(
            level="warning",
            message=f"resume of file={HASH_A} not applied: its download is {described}",
        )
    ]


@pytest.mark.asyncio
async def test_a_resume_of_a_file_not_tracked_asks_nothing_and_is_taken_the_others_left() -> None:
    download_action_store, download_client = AsyncioDownloadActionStore(), FakeDownloadClient()
    download_action_store.record_action(_retry(HASH_B))
    download_action_store.record_action(_resume(HASH_A))
    applier = _applier(
        download_action_store=download_action_store,
        tracked_download_store=FakeTrackedDownloadStore(),
        logger=FakeLogger(),
        download_client=download_client,
    )

    await applier.resume_pending()

    assert (download_client.resumed, download_action_store.read_pending_actions()) == (
        [],
        (_retry(HASH_B),),
    )
