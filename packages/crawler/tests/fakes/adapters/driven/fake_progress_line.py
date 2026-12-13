import threading
from datetime import timedelta

from p2pwatch.application.ports.driven.progress_line import ProgressLine

_TIMEOUT = timedelta(seconds=5)


class FakeProgressLine(ProgressLine):
    """Keeps each report's elapsed time and thread, and lets a test wait for the ``count``-th."""

    def __init__(self) -> None:
        self.elapsed: list[timedelta] = []
        self.threads: list[int] = []
        self._changed = threading.Condition()

    def report(self, *, elapsed: timedelta) -> None:
        with self._changed:
            self.elapsed.append(elapsed)
            self.threads.append(threading.get_ident())
            self._changed.notify_all()

    def wait_for(self, count: int, *, timeout: timedelta = _TIMEOUT) -> bool:
        with self._changed:
            return self._changed.wait_for(
                lambda: len(self.elapsed) >= count, timeout.total_seconds()
            )
