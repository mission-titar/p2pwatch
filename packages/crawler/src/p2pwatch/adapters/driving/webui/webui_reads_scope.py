"""``WebuiReadsScope``: opens what a page reads the two databases through."""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager

from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads


class WebuiReadsScope(ABC):
    """Opens a page's reads, such as the files list behind ``/files``, on connections of their
    own."""

    @abstractmethod
    def open_reads(self) -> AbstractContextManager[WebuiReads]:
        """The reads, entered and left on the thread that reads."""
