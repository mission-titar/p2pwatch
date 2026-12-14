"""``TrackedDownloadReader``: our tracked downloads, in ``local.db``, never merged: their state,
their target and when the client last listed them."""

from abc import ABC, abstractmethod
from datetime import datetime

from p2pwatch.domain.download.states import DownloadState
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.identifiers import FileId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.node_state import TrackedDownload


class TrackedDownloadReader(ABC):
    """Reads the tracked downloads."""

    @abstractmethod
    def is_tracked(self, file: FileKey) -> bool:
        """Whether ``file`` has a row, whatever its state."""

    @abstractmethod
    def read_tracked_download(self, file_id: FileId) -> TrackedDownload | None:
        """The download of ``file_id`` as its row holds it, such as one failed as ``rejected``;
        ``None`` when it is not tracked."""

    @abstractmethod
    def read_latest_seen_at_by_file(self) -> dict[FileKey, datetime]:
        """When the client last listed each queued or downloading download, else when it was
        queued, each aware in UTC."""

    @abstractmethod
    def read_tracked_states(self) -> dict[FileKey, DownloadState]:
        """Every tracked download's state."""

    @abstractmethod
    def read_queued_target_id(self, file: FileKey) -> TargetId | None:
        """The target ``file`` was queued for, ``None`` when it is not tracked."""
