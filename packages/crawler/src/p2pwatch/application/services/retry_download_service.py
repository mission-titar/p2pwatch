"""Records a retry of a failed download for the crawler's next download round."""

from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.application.ports.driving.retry_download_use_case import RetryDownloadUseCase
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.identifiers import FileId


class RetryDownloadService(RetryDownloadUseCase):
    def __init__(self, download_action_writer: DownloadActionWriter) -> None:
        self._download_action_writer = download_action_writer

    def retry_download(self, file_id: FileId) -> None:
        self._download_action_writer.record_action(
            DownloadAction(file_id=file_id, kind=DownloadActionKind.RETRY)
        )
