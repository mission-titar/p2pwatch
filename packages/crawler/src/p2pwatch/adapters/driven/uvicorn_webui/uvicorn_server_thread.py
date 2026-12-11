"""``UvicornServerThread``: the webui served by uvicorn on a thread and an event loop of its own."""

import asyncio
import copy
import logging
import socket
import threading
from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.types import Receive, Scope, Send
from uvicorn.config import LOGGING_CONFIG

_logger = logging.getLogger(__name__)


class _MetricsScrapeFilter(logging.Filter):
    """Drops the access line of a ``/metrics`` request, which Prometheus sends every few seconds."""

    def filter(self, record: logging.LogRecord) -> bool:
        return '"GET /metrics HTTP/' not in record.getMessage()


def _log_config() -> dict[str, Any]:
    """uvicorn's own logging, its access logger filtered by ``_MetricsScrapeFilter``."""
    log_config = copy.deepcopy(LOGGING_CONFIG)
    log_config["filters"] = {"metrics_scrapes": {"()": _MetricsScrapeFilter}}
    log_config["loggers"]["uvicorn.access"]["filters"] = ["metrics_scrapes"]
    return log_config


class _StartReportingServer(uvicorn.Server):
    """A ``uvicorn.Server`` that sets ``settled`` once its socket is bound."""

    def __init__(self, config: uvicorn.Config, *, settled: threading.Event) -> None:
        super().__init__(config)
        self._settled = settled

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        self._settled.set()


class AppScope(ABC):
    """Opens the app a thread serves, such as the webui's pages on that thread's read
    connections."""

    @abstractmethod
    def open_app(self) -> AbstractContextManager[Starlette]:
        """The app, entered and left on the thread that serves it."""


class UvicornServerThread:
    """Serves the webui on a daemon thread: a failure ends that thread, never the crawler."""

    # Bound by its thread inside the app's scope, before uvicorn serves.
    _app: Starlette

    def __init__(
        self,
        app_scope: AppScope,
        *,
        address: tuple[str, int],
        start_timeout_seconds: float,
        join_timeout_seconds: float,
    ) -> None:
        host, port = address
        self._app_scope = app_scope
        self._settled = threading.Event()
        self._server = _StartReportingServer(
            uvicorn.Config(
                self._forward,
                # Else uvicorn 0.55 loads a bound method as ASGI 2, and every request fails.
                interface="asgi3",
                host=host,
                port=port,
                log_config=_log_config(),
                log_level="info",
            ),
            settled=self._settled,
        )
        self._thread = threading.Thread(target=self._serve, name="webui", daemon=True)
        self._start_timeout_seconds = start_timeout_seconds
        self._join_timeout_seconds = join_timeout_seconds

    @property
    def bound_address(self) -> tuple[str, int]:
        host, port = self._server.servers[0].sockets[0].getsockname()[:2]
        return host, port

    def is_alive(self) -> bool:
        """Whether its thread still runs: it ends once uvicorn has stopped or failed."""
        return self._thread.is_alive()

    async def start(self) -> None:
        """Starts the thread, then waits, bounded, until uvicorn has bound or the thread ended."""
        self._thread.start()
        settled = await asyncio.to_thread(self._settled.wait, self._start_timeout_seconds)
        if not settled:
            _logger.error(
                "webui not serving: uvicorn did not start within %g s", self._start_timeout_seconds
            )
        elif self._server.started:
            _logger.info("webui serving on %s:%d (own thread)", *self.bound_address)

    async def stop(self) -> None:
        """Asks uvicorn to exit, then joins off the event loop so a shutdown deadline can cancel;
        a thread never started, such as one whose start raised, has nothing to stop."""
        if self._thread.ident is None:
            return
        self._server.should_exit = True
        await asyncio.to_thread(self._thread.join, self._join_timeout_seconds)

    def _serve(self) -> None:
        # uvicorn ends a failed bind with ``sys.exit``, whose traceback chains the ``OSError``.
        try:
            # Entered and left on this thread, which alone may use its connections.
            with self._app_scope.open_app() as app:
                self._app = app
                asyncio.run(self._server.serve())
        except (Exception, SystemExit) as error:
            _logger.error("webui thread ended on an error", exc_info=error)
        finally:
            self._settled.set()

    async def _forward(self, scope: Scope, receive: Receive, send: Send) -> None:  # noqa: PLR0917
        await self._app(scope, receive, send)
