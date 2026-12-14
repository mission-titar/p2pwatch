from collections.abc import Iterable
from datetime import datetime
from typing import Literal

from p2pwatch.application.ports.driven.tracked_download_reader import TrackedDownloadReader
from p2pwatch.application.ports.driven.tracked_download_writer import TrackedDownloadWriter
from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.download.status import DownloadStatus
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import FileId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import TrackedDownload
from p2pwatch.domain.store_error import StoreError


class FakeTrackedDownloadStore(TrackedDownloadWriter, TrackedDownloadReader):
    """Tracked downloads in memory, keyed by ``native_id``, each write's arguments kept for
    inspection; a ``fail_*`` knob makes its method, or its hashes, raise ``StoreError``."""

    def __init__(
        self,
        *,
        fail_record: bool = False,
        fail_set_state_for: set[str] | None = None,
        fail_set_completed_for: set[str] | None = None,
        fail_tracked_states: bool = False,
        fail_tracked_states_read: int | None = None,  # the one read, counted from 1, that fails
        fail_set_seen: bool = False,
        fail_set_untracked_for: set[str] | None = None,
        fail_read_tracked_download: bool = False,
    ) -> None:
        self.states: dict[str, DownloadState] = {}
        self.failures: dict[str, FailureReason | None] = {}
        self.queued_at: dict[str, datetime] = {}
        self.completed_at: dict[str, datetime] = {}
        self.seen: list[set[str]] = []
        self.seen_at: list[datetime] = []
        self.latest_seen_at: dict[str, datetime] = {}
        self._fail_record = fail_record
        self._fail_set_state_for = fail_set_state_for or set()
        self._fail_set_completed_for = fail_set_completed_for or set()
        self._fail_tracked_states = fail_tracked_states
        self._fail_tracked_states_read = fail_tracked_states_read
        self._tracked_states_reads = 0
        self._fail_set_seen = fail_set_seen
        self._fail_set_untracked_for = fail_set_untracked_for or set()
        self._fail_read_tracked_download = fail_read_tracked_download
        self._target_ids: dict[str, TargetId] = {}
        self._waiting_reasons: dict[str, WaitingReason | None] = {}
        self._bytes_done: dict[str, int] = {}
        self._latest_progress_at: dict[str, datetime] = {}

    def read_queued_target_id(self, file: FileKey) -> TargetId | None:
        return self._target_ids.get(file.native_id)

    def record_queued(self, file: FileKey, *, target_id: TargetId, queued_at: datetime) -> None:
        if self._fail_record:
            raise StoreError("downloads write failed")
        if file.native_id in self.states:
            return
        self.states[file.native_id] = DownloadState.QUEUED
        self._target_ids[file.native_id] = target_id
        self.queued_at[file.native_id] = queued_at
        self.latest_seen_at[file.native_id] = queued_at
        self._bytes_done[file.native_id] = 0

    def set_completed(self, file: FileKey, *, completed_at: datetime) -> None:
        if file.native_id in self._fail_set_completed_for:
            raise StoreError(f"set_completed({file.native_id}) failed")
        self.states[file.native_id] = DownloadState.COMPLETED
        self.failures[file.native_id] = None
        self.completed_at[file.native_id] = completed_at

    def set_state(
        self,
        file: FileKey,
        *,
        state: Literal[DownloadState.DOWNLOADING, DownloadState.FAILED, DownloadState.ABANDONED],
        failure_reason: FailureReason | None = None,
    ) -> None:
        if file.native_id in self._fail_set_state_for:
            raise StoreError(f"set_state({file.native_id}) failed")
        self.states[file.native_id] = state
        self.failures[file.native_id] = failure_reason

    def set_untracked(self, file: FileKey) -> None:
        if file.native_id in self._fail_set_untracked_for:
            raise StoreError(f"set_untracked({file.native_id}) failed")
        for values in (
            self.states,
            self.failures,
            self.queued_at,
            self.completed_at,
            self.latest_seen_at,
            self._target_ids,
            self._waiting_reasons,
            self._bytes_done,
            self._latest_progress_at,
        ):
            values.pop(file.native_id, None)

    def read_tracked_download(self, file_id: FileId) -> TrackedDownload | None:
        if self._fail_read_tracked_download:
            raise StoreError("read_tracked_download failed")
        file = next((key for key in map(_ed2k_file, self.states) if key.file_id == file_id), None)
        if file is None:
            return None
        native_id = file.native_id
        return TrackedDownload(
            file=file,
            target_id=self._target_ids[native_id],
            state=self.states[native_id],
            queued_at=self.queued_at[native_id],
            completed_at=self.completed_at.get(native_id),
            bytes_done=self._bytes_done.get(native_id),
            latest_progress_at=self._latest_progress_at.get(native_id),
            waiting_reason=self._waiting_reasons.get(native_id),
            failure_reason=self.failures.get(native_id),
        )

    def is_tracked(self, file: FileKey) -> bool:
        return file.native_id in self.states

    def set_seen(self, statuses: Iterable[DownloadStatus], *, seen_at: datetime) -> None:
        if self._fail_set_seen:
            raise StoreError("set_seen failed")
        statuses = tuple(statuses)
        self.seen.append({status.file.native_id for status in statuses})
        self.seen_at.append(seen_at)
        self.latest_seen_at.update({s.file.native_id: seen_at for s in statuses})
        for status in statuses:
            native_id = status.file.native_id
            if native_id not in self.states:
                continue
            if status.bytes_done > self._bytes_done.get(native_id, 0):
                self._latest_progress_at[native_id] = seen_at
            self._bytes_done[native_id] = status.bytes_done
            self._waiting_reasons[native_id] = status.waiting_reason

    def read_latest_seen_at_by_file(self) -> dict[FileKey, datetime]:
        return {
            FileKey(network=Network.ED2K, native_id=h): latest_seen_at
            for h, latest_seen_at in self.latest_seen_at.items()
            if self.states.get(h) in {DownloadState.QUEUED, DownloadState.DOWNLOADING}
        }

    def read_tracked_states(self) -> dict[FileKey, DownloadState]:
        self._tracked_states_reads += 1
        if (
            self._fail_tracked_states
            or self._tracked_states_reads == self._fail_tracked_states_read
        ):
            raise StoreError("read_tracked_states failed")
        return {
            FileKey(network=Network.ED2K, native_id=h): state for h, state in self.states.items()
        }


def _ed2k_file(native_id: str) -> FileKey:
    return FileKey(network=Network.ED2K, native_id=native_id)
