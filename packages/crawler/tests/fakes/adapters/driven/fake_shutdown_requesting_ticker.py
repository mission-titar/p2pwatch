from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Protocol

from p2pwatch.application.ports.driven.progress_line import ProgressLine
from p2pwatch.application.ports.driven.ticker import Ticker


class ShutdownRequest(Protocol):
    def __call__(self) -> None: ...


class FakeShutdownRequestingTicker(Ticker):
    """Calls ``request_shutdown`` as each block is entered, then runs it, never ticking."""

    def __init__(self, request_shutdown: ShutdownRequest) -> None:
        self._request_shutdown = request_shutdown

    @contextmanager
    def ticking(self, progress_line: ProgressLine, *, period: timedelta) -> Iterator[None]:
        self._request_shutdown()
        yield
