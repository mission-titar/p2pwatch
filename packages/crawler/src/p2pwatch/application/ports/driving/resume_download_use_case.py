"""``ResumeDownloadUseCase``: resumes a download aMule stopped or paused."""

from abc import ABC, abstractmethod

from p2pwatch.domain.identifiers import FileId


class ResumeDownloadUseCase(ABC):
    """Asks the crawler to resume a download stopped or paused, from any thread."""

    @abstractmethod
    def resume_download(self, file_id: FileId) -> None:
        """Returns at once: the first download round that reaches aMule asks it to resume the
        download of ``file_id`` if it waits ``stopped`` or ``paused``."""
