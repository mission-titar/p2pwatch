"""``ShutdownRequestReader``: whether the crawler's shutdown was requested."""

from abc import ABC, abstractmethod


class ShutdownRequestReader(ABC):
    """Reads the shutdown request: its predicate from any thread, its wait on the crawler's loop
    only.

    No shutdown is requested at first.
    """

    @abstractmethod
    def is_shutdown_requested(self) -> bool:
        """Whether the crawler's graceful shutdown was requested, true from the request's call, on
        any thread."""

    @abstractmethod
    async def wait_until_shutdown_requested(self) -> None:
        """Returns once the request reaches the crawler's loop, at once if it was made before."""
