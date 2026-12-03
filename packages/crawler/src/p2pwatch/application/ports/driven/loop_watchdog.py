"""The loop's watchdog, injectable: ``LoopWatchdog`` stops the process once its loop freezes."""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager


class LoopWatchdog(ABC):
    """Stops the process with every thread's stack, exit 1, once the running loop has not turned for
    its timeout, for Docker to start it again."""

    @abstractmethod
    def exit_if_the_loop_freezes(self) -> AbstractContextManager[None]:
        """Watches the running loop while the context is open, and no longer once it has closed,
        on a raise too."""
