"""``SqliteTrackedDownloadStore``: the state of downloads (local.db, download spec §7).

Implements persistence of the downloads managed by the crawler. ``downloads`` is NOT
append-only (mutable state, not the catalog) → UPSERT/UPDATE/DELETE allowed, no triggers. Same
disciplines as the other stores (data-model spec §7): the given instant converted BEFORE ``BEGIN``,
``immediate_transaction``, ``wrap_sqlite_errors``.

Methods take a ``FileKey``, ``read_tracked_download`` its ``file_id`` alone; rows are keyed by
it (stage 2 spec D19). Each write stores the instant its caller gives it. ``record_queued`` is
dedup-safe (PK = ``file_id``, ``ON CONFLICT DO NOTHING``); ``set_completed`` stamps
``completed_at_micros``; ``set_seen`` stamps ``latest_seen_at_micros`` and the lifecycle columns
(stage 2 spec D12), which ``read_latest_seen_at_by_file`` reads back for the lost-download
detection; ``read_tracked_states`` returns the file→state map (the download job reconciles the
client's list with it); ``set_untracked`` deletes a row, which a retry queues anew.
"""

import sqlite3
from collections.abc import Iterable
from datetime import datetime
from typing import Literal

from p2pwatch.adapters.driven.persistence_sqlite.errors import (
    PersistenceError,
    wrap_sqlite_errors,
    wrap_stored_value_errors,
)
from p2pwatch.adapters.driven.persistence_sqlite.immediate_transaction import immediate_transaction
from p2pwatch.adapters.driven.persistence_sqlite.micros import instant_to_micros, micros_to_instant
from p2pwatch.adapters.driven.persistence_sqlite.tracked_download_read import (
    tracked_download_from_row,
)
from p2pwatch.application.ports.driven.tracked_download_reader import TrackedDownloadReader
from p2pwatch.application.ports.driven.tracked_download_writer import TrackedDownloadWriter
from p2pwatch.domain.download.states import DownloadState, FailureReason
from p2pwatch.domain.download.status import DownloadStatus
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import FileId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import TrackedDownload

_INSERT_QUEUED = """
INSERT INTO downloads
    (file_id, network, native_id, target_id, state, queued_at_micros, latest_seen_at_micros,
     bytes_done)
VALUES (?, ?, ?, ?, 'queued', ?, ?, 0)
ON CONFLICT (file_id) DO NOTHING
"""

_SET_STATE = "UPDATE downloads SET state = ?, failure_reason = ? WHERE file_id = ?"

_SET_STATE_COMPLETED = """
UPDATE downloads SET state = ?, failure_reason = NULL, completed_at_micros = ? WHERE file_id = ?
"""

_SET_UNTRACKED = "DELETE FROM downloads WHERE file_id = ?"

_IS_TRACKED = "SELECT 1 FROM downloads WHERE file_id = ?"

_TRACKED_DOWNLOAD = """
SELECT
    network,
    native_id,
    target_id,
    state,
    queued_at_micros,
    completed_at_micros,
    bytes_done,
    latest_progress_at_micros,
    waiting_reason,
    failure_reason
FROM downloads
WHERE file_id = ?
"""

_TRACKED_STATES = "SELECT network, native_id, state FROM downloads"

_QUEUED_TARGET_ID = "SELECT target_id FROM downloads WHERE file_id = ?"

# Every right-hand side reads the row as it was, so the CASE compares against the old bytes.
_MARK_SEEN = """
UPDATE downloads SET
    latest_seen_at_micros = :seen_at_micros,
    latest_progress_at_micros =
        CASE WHEN :bytes_done > bytes_done THEN :seen_at_micros ELSE latest_progress_at_micros END,
    bytes_done = :bytes_done,
    waiting_reason = :waiting_reason
WHERE file_id = :file_id
"""

# Queued and downloading alone: the downloads a client is meant to list, whose loss is measured.
_LATEST_SEEN_AT_BY_FILE = """
SELECT network, native_id, COALESCE(latest_seen_at_micros, queued_at_micros) AS seen_at_micros
FROM downloads
WHERE state IN ('queued', 'downloading')
"""


class SqliteTrackedDownloadStore(TrackedDownloadWriter, TrackedDownloadReader):
    """SQLite implementation of the downloads' ports."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    def record_queued(self, file: FileKey, *, target_id: TargetId, queued_at: datetime) -> None:
        """INSERT of a ``queued`` download (dedup-safe: a duplicate is ignored)."""
        queued_at_micros = instant_to_micros(queued_at)
        with wrap_sqlite_errors(), immediate_transaction(self._connection):
            self._connection.execute(
                _INSERT_QUEUED,
                (
                    file.file_id,
                    file.network,
                    file.native_id,
                    target_id,
                    queued_at_micros,
                    queued_at_micros,
                ),
            )

    def set_state(
        self,
        file: FileKey,
        *,
        state: Literal[DownloadState.DOWNLOADING, DownloadState.FAILED, DownloadState.ABANDONED],
        failure_reason: FailureReason | None = None,
    ) -> None:
        """Sets the state and ``failure_reason``, cleared only by another ``set_state`` or
        ``set_completed``; ``failed`` keeps ``completed_at_micros``; the file must be tracked."""
        with wrap_sqlite_errors():
            cursor = self._connection.execute(
                _SET_STATE, (state.value, failure_reason, file.file_id)
            )
        if cursor.rowcount != 1:
            raise PersistenceError(f"download {file.native_id} not found (caller bug)")

    def set_completed(self, file: FileKey, *, completed_at: datetime) -> None:
        """Marks the download ``completed`` at ``completed_at`` and clears its ``failure_reason``.

        Requires an existing download (an unknown file → ``PersistenceError``: caller-code bug).
        """
        with wrap_sqlite_errors():
            cursor = self._connection.execute(
                _SET_STATE_COMPLETED,
                (DownloadState.COMPLETED.value, instant_to_micros(completed_at), file.file_id),
            )
        if cursor.rowcount != 1:
            raise PersistenceError(f"download {file.native_id} not found (caller bug)")

    def is_tracked(self, file: FileKey) -> bool:
        """``True`` if this file is already known to ``downloads`` (dedup, spec §6)."""
        with wrap_sqlite_errors():
            row = self._connection.execute(_IS_TRACKED, (file.file_id,)).fetchone()
        return row is not None

    def set_untracked(self, file: FileKey) -> None:
        with wrap_sqlite_errors():
            self._connection.execute(_SET_UNTRACKED, (file.file_id,))

    def read_tracked_download(self, file_id: FileId) -> TrackedDownload | None:
        with wrap_sqlite_errors():
            row = self._connection.execute(_TRACKED_DOWNLOAD, (file_id,)).fetchone()
        return None if row is None else tracked_download_from_row(row)

    def set_seen(self, statuses: Iterable[DownloadStatus], *, seen_at: datetime) -> None:
        """Stamps ``latest_seen_at_micros`` and the progress of each download the client lists.

        ``latest_progress_at_micros`` moves only when ``bytes_done`` grows. An unknown file updates
        nothing (a shared file the crawler never queued): no error.
        """
        seen_at_micros = instant_to_micros(seen_at)
        with wrap_sqlite_errors():
            self._connection.executemany(
                _MARK_SEEN,
                [
                    {
                        "seen_at_micros": seen_at_micros,
                        "bytes_done": status.bytes_done,
                        "waiting_reason": status.waiting_reason,
                        "file_id": status.file.file_id,
                    }
                    for status in statuses
                ],
            )

    def read_latest_seen_at_by_file(self) -> dict[FileKey, datetime]:
        """Each ``queued`` or ``downloading`` download's latest seen instant: when the client last
        listed it, else when it was queued."""
        with wrap_sqlite_errors():
            rows = self._connection.execute(_LATEST_SEEN_AT_BY_FILE).fetchall()
        with wrap_stored_value_errors():
            return {
                FileKey(
                    network=Network(row["network"]), native_id=row["native_id"]
                ): micros_to_instant(row["seen_at_micros"])
                for row in rows
            }

    def read_tracked_states(self) -> dict[FileKey, DownloadState]:
        """File→state map of ALL tracked downloads, whatever their state."""
        with wrap_sqlite_errors():
            rows = self._connection.execute(_TRACKED_STATES).fetchall()
        with wrap_stored_value_errors():
            return {
                FileKey(network=Network(row["network"]), native_id=row["native_id"]): DownloadState(
                    row["state"]
                )
                for row in rows
            }

    def read_queued_target_id(self, file: FileKey) -> TargetId | None:
        """``target_id`` the file was queued for, or ``None`` (never queued).

        The download job uses it to label the completion notification; ``None`` is a normal
        case (a shared file the crawler never queued), reported as ``unknown``.
        """
        with wrap_sqlite_errors():
            row = self._connection.execute(_QUEUED_TARGET_ID, (file.file_id,)).fetchone()
        if row is None:
            return None
        return TargetId(row["target_id"])
