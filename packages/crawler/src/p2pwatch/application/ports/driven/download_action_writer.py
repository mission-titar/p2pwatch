"""``DownloadActionWriter``: the operator's actions on a download, pending until a download round
takes them."""

from abc import ABC, abstractmethod

from p2pwatch.domain.download.action import DownloadAction


class DownloadActionWriter(ABC):
    """Records each action from any thread, such as a retry the webui asks for, and its taking on
    the crawler's loop."""

    @abstractmethod
    def record_action(self, action: DownloadAction) -> None:
        """Records ``action`` pending, after those already pending, and ends the reader's wait."""

    @abstractmethod
    def set_action_taken(self, action: DownloadAction) -> None:
        """Takes ``action`` out of the pending ones, applied or not."""
