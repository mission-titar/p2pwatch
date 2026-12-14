"""``DownloadActionReader``: the operator's actions on a download, pending until a download round
takes them."""

from abc import ABC, abstractmethod

from p2pwatch.domain.download.action import DownloadAction


class DownloadActionReader(ABC):
    """Reads the pending actions and waits for the next one, on the crawler's loop.

    No action is pending at first.
    """

    @abstractmethod
    def read_pending_actions(self) -> tuple[DownloadAction, ...]:
        """The actions recorded and not taken yet, the oldest first."""

    @abstractmethod
    async def wait_until_action_recorded(self) -> None:
        """Returns once an action is recorded after the previous wait returned, at once if one
        was: an action left pending wakes no other wait."""
