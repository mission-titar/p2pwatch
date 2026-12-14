from collections.abc import Iterator
from contextlib import contextmanager

from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.adapters.driving.webui.webui_reads_scope import WebuiReadsScope


class FakeWebuiReadsScope(WebuiReadsScope):
    """Yields ``reads`` at each opening."""

    def __init__(self, reads: WebuiReads) -> None:
        self._reads = reads

    @contextmanager
    def open_reads(self) -> Iterator[WebuiReads]:
        yield self._reads
