"""``ShutdownRequestWriter``: whether the crawler's shutdown was requested."""

from abc import ABC, abstractmethod


class ShutdownRequestWriter(ABC):
    """Requests the shutdown from any thread: each call returns at once, the request follows."""

    @abstractmethod
    def set_shutdown_requested(self) -> None:
        """The crawler shuts down gracefully, and the container restarts it."""
