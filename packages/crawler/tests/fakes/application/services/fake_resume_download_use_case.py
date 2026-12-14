from p2pwatch.application.ports.driving.resume_download_use_case import ResumeDownloadUseCase
from p2pwatch.domain.identifiers import FileId


class FakeResumeDownloadUseCase(ResumeDownloadUseCase):
    """Keeps the file of each resume asked."""

    def __init__(self) -> None:
        self.file_ids: list[FileId] = []

    def resume_download(self, file_id: FileId) -> None:
        self.file_ids.append(file_id)
