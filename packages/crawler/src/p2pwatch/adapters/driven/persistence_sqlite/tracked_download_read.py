"""Every read of a tracked download, ``local.db``'s ``downloads`` row as a ``TrackedDownload``."""

from datetime import datetime
from enum import StrEnum

from p2pwatch.adapters.driven.persistence_sqlite.errors import wrap_stored_value_errors
from p2pwatch.adapters.driven.persistence_sqlite.micros import micros_to_instant
from p2pwatch.adapters.driven.persistence_sqlite.named_row import NamedRow
from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import TrackedDownload


def _instant(micros: int | None) -> datetime | None:
    return None if micros is None else micros_to_instant(micros)


def _optional[Reason: StrEnum](reason_type: type[Reason], *, stored: str | None) -> Reason | None:
    return None if stored is None else reason_type(stored)


@wrap_stored_value_errors()
def tracked_download_from_row(row: NamedRow) -> TrackedDownload:
    """A row of ``downloads`` as its tracked download."""
    return TrackedDownload(
        file=FileKey(network=Network(row["network"]), native_id=row["native_id"]),
        target_id=TargetId(row["target_id"]),
        state=DownloadState(row["state"]),
        queued_at=micros_to_instant(row["queued_at_micros"]),
        completed_at=_instant(row["completed_at_micros"]),
        bytes_done=row["bytes_done"],
        latest_progress_at=_instant(row["latest_progress_at_micros"]),
        waiting_reason=_optional(WaitingReason, stored=row["waiting_reason"]),
        failure_reason=_optional(FailureReason, stored=row["failure_reason"]),
    )
