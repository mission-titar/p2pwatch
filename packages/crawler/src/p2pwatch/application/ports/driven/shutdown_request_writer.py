"""``ShutdownRequestWriter``: whether the crawler's shutdown was requested."""

from abc import ABC, abstractmethod


class ShutdownRequestWriter(ABC):
    """Requests the shutdown from any thread, a signal's handler included: its reader sees it from
    the call on."""

    @abstractmethod
    def set_shutdown_requested(self) -> None:
        """The crawler shuts down gracefully, and the container restarts it."""
