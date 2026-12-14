"""``tracked_download_read``'s own tests: a row as its tracked download, a value no store writes."""

from typing import Any

import pytest

from p2pwatch.adapters.driven.persistence_sqlite.errors import PersistenceError
from p2pwatch.adapters.driven.persistence_sqlite.micros import micros_to_instant
from p2pwatch.adapters.driven.persistence_sqlite.named_row import NamedRow
from p2pwatch.adapters.driven.persistence_sqlite.tracked_download_read import (
    tracked_download_from_row,
)
from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import TrackedDownload

_ROW: dict[str, Any] = {
    "network": "ed2k",
    "native_id": "a" * 32,
    "target_id": "062A",
    "state": "failed",
    "queued_at_micros": 1_780_000_000_000_000,
    "completed_at_micros": 1_780_000_000_000_001,
    "bytes_done": 734_003_200,
    "latest_progress_at_micros": 1_780_000_000_000_002,
    "waiting_reason": "paused",
    "failure_reason": "lost",
}
_UNKNOWN = {"completed_at_micros": None, "bytes_done": None, "latest_progress_at_micros": None}


def test_a_row_is_read_as_its_tracked_download() -> None:
    assert tracked_download_from_row(NamedRow(_ROW)) == TrackedDownload(
        file=FileKey(network=Network.ED2K, native_id="a" * 32),
        target_id=TargetId("062A"),
        state=DownloadState.FAILED,
        queued_at=micros_to_instant(1_780_000_000_000_000),
        completed_at=micros_to_instant(1_780_000_000_000_001),
        bytes_done=734_003_200,
        latest_progress_at=micros_to_instant(1_780_000_000_000_002),
        waiting_reason=WaitingReason.PAUSED,
        failure_reason=FailureReason.LOST,
    )


def test_a_row_s_unknown_instants_bytes_and_reasons_are_read_as_none() -> None:
    download = tracked_download_from_row(
        NamedRow(_ROW | _UNKNOWN | {"waiting_reason": None, "failure_reason": None})
    )
    assert (
        download.completed_at,
        download.bytes_done,
        download.latest_progress_at,
        download.waiting_reason,
        download.failure_reason,
    ) == (None, None, None, None, None)


@pytest.mark.parametrize(
    "corruption",
    [{"state": "bogus"}, {"waiting_reason": "bogus"}, {"queued_at_micros": 2**62}],
    ids=["unknown state", "unknown waiting reason", "queuing past year 9999"],
)
def test_a_stored_value_no_store_writes_raises_persistence_error(
    corruption: dict[str, Any],
) -> None:
    with pytest.raises(PersistenceError, match="^a stored value cannot be read: "):
        tracked_download_from_row(NamedRow(_ROW | corruption))
