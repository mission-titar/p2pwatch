"""Progress, injectable: ``Ticker`` reports beside a long synchronous block."""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from datetime import timedelta

from p2pwatch.application.ports.driven.progress_line import ProgressLine


class Ticker(ABC):
    """Reports progress every period while a synchronous block holds the thread that runs it."""

    @abstractmethod
    def ticking(
        self, progress_line: ProgressLine, *, period: timedelta
    ) -> AbstractContextManager[None]:
        """Calls ``progress_line.report`` a period or more after the previous call, with the time
        since the block began, while the block runs; never once it has exited."""
