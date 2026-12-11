import threading
from collections.abc import Iterator
from contextlib import contextmanager

from starlette.applications import Starlette

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import AppScope


class FakeAppScope(AppScope):
    """Yields ``app`` at each opening, recording the thread that enters it and the one that leaves
    it."""

    def __init__(self, app: Starlette) -> None:
        self._app = app
        self.threads: list[tuple[str, str]] = []

    @contextmanager
    def open_app(self) -> Iterator[Starlette]:
        self.threads.append(("enter", threading.current_thread().name))
        try:
            yield self._app
        finally:
            self.threads.append(("exit", threading.current_thread().name))
