"""``AbandonDownloadUseCase``: abandons a download queued or downloading."""

from abc import ABC, abstractmethod

from p2pwatch.domain.identifiers import FileId


class AbandonDownloadUseCase(ABC):
    """Asks the crawler to abandon a download, from any thread."""

    @abstractmethod
    def abandon_download(self, file_id: FileId) -> None:
        """Returns at once: the next download round marks the download of ``file_id`` abandoned
        if it is queued or downloading, then each round cancels it in aMule."""
