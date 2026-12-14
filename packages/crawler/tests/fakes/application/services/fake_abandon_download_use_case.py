from p2pwatch.application.ports.driving.abandon_download_use_case import AbandonDownloadUseCase
from p2pwatch.domain.identifiers import FileId


class FakeAbandonDownloadUseCase(AbandonDownloadUseCase):
    """Keeps the file of each abandon asked."""

    def __init__(self) -> None:
        self.file_ids: list[FileId] = []

    def abandon_download(self, file_id: FileId) -> None:
        self.file_ids.append(file_id)
