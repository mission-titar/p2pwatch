"""Records a resume of a download for the crawler's next download round."""

from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.application.ports.driving.resume_download_use_case import ResumeDownloadUseCase
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.identifiers import FileId


class ResumeDownloadService(ResumeDownloadUseCase):
    def __init__(self, download_action_writer: DownloadActionWriter) -> None:
        self._download_action_writer = download_action_writer

    def resume_download(self, file_id: FileId) -> None:
        self._download_action_writer.record_action(
            DownloadAction(file_id=file_id, kind=DownloadActionKind.RESUME)
        )
