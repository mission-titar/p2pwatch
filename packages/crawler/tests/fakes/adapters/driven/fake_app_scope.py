import threading
from collections.abc import Iterator
from contextlib import contextmanager

from starlette.applications import Starlette


class FakeAppScope:
    """Yields ``app`` in each scope it gives, recording the thread that enters the scope and the one
    that leaves it."""

    def __init__(self, app: Starlette) -> None:
        self._app = app
        self.threads: list[tuple[str, str]] = []

    @contextmanager
    def __call__(self) -> Iterator[Starlette]:
        self.threads.append(("enter", threading.current_thread().name))
        try:
            yield self._app
        finally:
            self.threads.append(("exit", threading.current_thread().name))
