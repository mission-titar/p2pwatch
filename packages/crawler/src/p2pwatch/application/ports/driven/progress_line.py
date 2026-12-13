"""A progress line, injectable: ``ProgressLine`` reports a block ``Ticker`` watches."""

from abc import ABC, abstractmethod
from datetime import timedelta


class ProgressLine(ABC):
    """The progress line of a block a ticker watches, such as the migrations' or a copy's."""

    @abstractmethod
    def report(self, *, elapsed: timedelta) -> None:
        """Reports the block's progress, ``elapsed`` the time since it began."""
