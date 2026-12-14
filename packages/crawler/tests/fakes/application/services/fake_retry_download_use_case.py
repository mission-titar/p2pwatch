from p2pwatch.application.ports.driving.retry_download_use_case import RetryDownloadUseCase
from p2pwatch.domain.identifiers import FileId


class FakeRetryDownloadUseCase(RetryDownloadUseCase):
    """Keeps the file of each retry asked."""

    def __init__(self) -> None:
        self.file_ids: list[FileId] = []

    def retry_download(self, file_id: FileId) -> None:
        self.file_ids.append(file_id)
