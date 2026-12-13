from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta

from p2pwatch.application.ports.driven.progress_line import ProgressLine
from p2pwatch.application.ports.driven.ticker import Ticker


@dataclass(kw_only=True)
class _OpenBlock:
    progress_line: ProgressLine
    period: timedelta
    elapsed: timedelta = timedelta(0)


class FakeTicker(Ticker):
    """Its time passes on demand: each ``tick()`` lets a period pass for the block open, if any;
    ``periods`` keeps each block's period."""

    def __init__(self) -> None:
        self.periods: list[timedelta] = []
        self._open_block: _OpenBlock | None = None

    @contextmanager
    def ticking(self, progress_line: ProgressLine, *, period: timedelta) -> Iterator[None]:
        self.periods.append(period)
        self._open_block = _OpenBlock(progress_line=progress_line, period=period)
        try:
            yield
        finally:
            self._open_block = None

    def tick(self) -> None:
        if self._open_block is not None:
            self._open_block.elapsed += self._open_block.period
            self._open_block.progress_line.report(elapsed=self._open_block.elapsed)
