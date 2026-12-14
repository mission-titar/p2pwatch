"""Records an abandon of a download for the crawler's next download round."""

from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.application.ports.driving.abandon_download_use_case import AbandonDownloadUseCase
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.identifiers import FileId


class AbandonDownloadService(AbandonDownloadUseCase):
    def __init__(self, download_action_writer: DownloadActionWriter) -> None:
        self._download_action_writer = download_action_writer

    def abandon_download(self, file_id: FileId) -> None:
        self._download_action_writer.record_action(
            DownloadAction(file_id=file_id, kind=DownloadActionKind.ABANDON)
        )
