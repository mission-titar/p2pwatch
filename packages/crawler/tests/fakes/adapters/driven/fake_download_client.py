from dataclasses import replace

from p2pwatch.application.ports.driven.download_client import DownloadClient
from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.states import WaitingReason
from p2pwatch.domain.download.status import DownloadStatus
from p2pwatch.domain.file_key import FileKey

_RESUMED_REASONS = frozenset({WaitingReason.STOPPED, WaitingReason.PAUSED})


class FakeDownloadClient(DownloadClient):
    """SCRIPTED ``downloads()`` snapshots, captures the started requests, and the cancelled and
    the resumed files."""

    def __init__(
        self,
        *,
        listed: list[tuple[DownloadStatus, ...]] | None = None,
        list_failures: list[Exception] | None = None,
        start_failures: list[Exception] | None = None,
        cancel_failures: list[Exception] | None = None,
        resume_failures: list[Exception] | None = None,
    ) -> None:
        self._listed = list(listed or [()])
        self._list_failures = list(list_failures or [])
        self._start_failures = list(start_failures or [])
        self._cancel_failures = list(cancel_failures or [])
        self._resume_failures = list(resume_failures or [])
        self.started: list[DownloadRequest] = []
        self.cancelled: list[FileKey] = []
        self.resumed: list[FileKey] = []

    async def start(self, request: DownloadRequest) -> None:
        if self._start_failures:
            raise self._start_failures.pop(0)
        self.started.append(request)

    async def downloads(self) -> tuple[DownloadStatus, ...]:
        if self._list_failures:
            raise self._list_failures.pop(0)
        return self._listed.pop(0) if self._listed else ()

    async def cancel(self, file: FileKey) -> None:
        """Lists ``file`` in none of the snapshots to come."""
        if self._cancel_failures:
            raise self._cancel_failures.pop(0)
        self.cancelled.append(file)
        self._listed = [
            tuple(status for status in snapshot if status.file != file) for snapshot in self._listed
        ]

    async def resume(self, file: FileKey) -> None:
        """Lists ``file``, stopped or paused, waiting for nothing in the snapshots to come."""
        if self._resume_failures:
            raise self._resume_failures.pop(0)
        self.resumed.append(file)
        self._listed = [
            tuple(
                replace(status, waiting_reason=None)
                if status.file == file and status.waiting_reason in _RESUMED_REASONS
                else status
                for status in snapshot
            )
            for snapshot in self._listed
        ]
