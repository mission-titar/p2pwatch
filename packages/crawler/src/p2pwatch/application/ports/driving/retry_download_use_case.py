"""``RetryDownloadUseCase``: retries a download abandoned, or one aMule rejected or lost."""

from abc import ABC, abstractmethod

from p2pwatch.domain.identifiers import FileId


class RetryDownloadUseCase(ABC):
    """Asks the crawler to retry a download abandoned or failed, from any thread."""

    @abstractmethod
    def retry_download(self, file_id: FileId) -> None:
        """Returns at once: the next download round removes the row of ``file_id`` if it was
        abandoned, or failed as ``rejected`` or ``lost``, and queues the file again if it is still
        a candidate."""
