"""``RetryDownloadUseCase``: retries a download aMule rejected or lost."""

from abc import ABC, abstractmethod

from p2pwatch.domain.identifiers import FileId


class RetryDownloadUseCase(ABC):
    """Asks the crawler to retry a failed download, from any thread."""

    @abstractmethod
    def retry_download(self, file_id: FileId) -> None:
        """Returns at once: the next download round removes the row of ``file_id`` if it failed as
        ``rejected`` or ``lost``, and queues the file again if it is still a candidate."""
