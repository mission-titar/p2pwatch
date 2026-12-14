"""Applies the operator's actions on the tracked downloads, such as a retry asked on the Node
page."""

from typing import assert_never

from p2pwatch.application.ports.driven.download_action_reader import DownloadActionReader
from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.application.ports.driven.logger import Logger
from p2pwatch.application.ports.driven.tracked_download_reader import TrackedDownloadReader
from p2pwatch.application.ports.driven.tracked_download_writer import TrackedDownloadWriter
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind, can_retry
from p2pwatch.domain.node_state import TrackedDownload
from p2pwatch.domain.store_error import StoreError


def _described(download: TrackedDownload) -> str:
    """``failed as rejected``, or the state alone for a download without a failure."""
    if download.failure_reason is None:
        return download.state.value
    return f"{download.state} as {download.failure_reason}"


class DownloadActionApplier:
    """Applies each pending action to its download's row, such as a retry that removes the row of
    a download aMule rejected, so that the round's decision queues the file again."""

    def __init__(
        self,
        *,
        download_action_reader: DownloadActionReader,
        download_action_writer: DownloadActionWriter,
        tracked_download_reader: TrackedDownloadReader,
        tracked_download_writer: TrackedDownloadWriter,
        logger: Logger,
    ) -> None:
        self._download_action_reader = download_action_reader
        self._download_action_writer = download_action_writer
        self._tracked_download_reader = tracked_download_reader
        self._tracked_download_writer = tracked_download_writer
        self._logger = logger

    def apply_pending_actions(self) -> bool:
        """Takes each pending action, applied or logged as not applying; returns whether each was
        taken, a store failure leaving its action for the next round."""
        taken_each = True
        for action in self._download_action_reader.read_pending_actions():
            try:
                self._apply(action)
            except StoreError as error:
                self._logger.error(
                    "%s of file id %s: store failure (%s), left pending for the next round",
                    action.kind,
                    action.file_id.hex(),
                    error,
                )
                taken_each = False
                continue
            self._download_action_writer.set_action_taken(action)
        return taken_each

    def _apply(self, action: DownloadAction) -> None:
        download = self._tracked_download_reader.read_tracked_download(action.file_id)
        if download is None:
            self._logger.warning(
                "%s of file id %s not applied: no download tracked",
                action.kind,
                action.file_id.hex(),
            )
            return
        match action.kind:
            case DownloadActionKind.RETRY:
                self._retry(download)
            case _:  # pragma: no cover
                assert_never(action.kind)

    def _retry(self, download: TrackedDownload) -> None:
        native_id = download.file.native_id
        if not can_retry(download.state, failure_reason=download.failure_reason):
            self._logger.warning(
                "retry of file=%s not applied: its download is %s", native_id, _described(download)
            )
            return
        self._tracked_download_writer.set_untracked(download.file)
        self._logger.info(
            "retry of file=%s: its download failed as %s is no longer tracked, the file is"
            " decided again",
            native_id,
            download.failure_reason,
        )
