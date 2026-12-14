"""What the crawler expects from any client that downloads; its errors are in ``client_errors``."""

from abc import ABC, abstractmethod

from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.status import DownloadStatus
from p2pwatch.domain.file_key import FileKey


class DownloadClient(ABC):
    """Queues downloads, cancels or resumes them, and reports them."""

    @abstractmethod
    async def start(self, request: DownloadRequest) -> None:
        """Queues the requested file."""

    @abstractmethod
    async def downloads(self) -> tuple[DownloadStatus, ...]:
        """Every download the client knows, completed ones included."""

    @abstractmethod
    async def cancel(self, file: FileKey) -> None:
        """Cancels the download of ``file`` and deletes what the client received of it; a file
        the client does not hold stays so."""

    @abstractmethod
    async def resume(self, file: FileKey) -> None:
        """Resumes the download of ``file``, stopped or paused; a file the client does not hold
        stays so."""
