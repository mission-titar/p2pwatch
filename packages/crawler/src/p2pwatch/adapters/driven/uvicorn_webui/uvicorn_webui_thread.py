"""``UvicornWebuiThread``: the webui served by uvicorn on its latest thread, each built anew with a
new app, relaunched once its watch finds it ended; ``serving_webui`` serves it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import (
    AppScope,
    UvicornServerThread,
)
from p2pwatch.application.ports.driven.webui_thread import WebuiThread


class UvicornWebuiThread(WebuiThread):
    """Serves the webui on its latest thread, the first given started, each relaunch stopping it
    before serving on one built anew."""

    def __init__(
        self,
        first: UvicornServerThread,
        *,
        app_scope: AppScope,
        address: tuple[str, int],
        start_timeout_seconds: float,
        join_timeout_seconds: float,
    ) -> None:
        self._latest = first
        self._app_scope = app_scope
        self._address = address
        self._start_timeout_seconds = start_timeout_seconds
        self._join_timeout_seconds = join_timeout_seconds

    def is_alive(self) -> bool:
        return self._latest.is_alive()

    async def relaunch(self) -> None:
        await self._latest.stop()
        self._latest = await _started(
            self._app_scope,
            address=self._address,
            start_timeout_seconds=self._start_timeout_seconds,
            join_timeout_seconds=self._join_timeout_seconds,
        )

    async def stop(self) -> None:
        """Stops its latest thread."""
        await self._latest.stop()


@asynccontextmanager
async def serving_webui(
    app_scope: AppScope,
    *,
    address: tuple[str, int],
    start_timeout_seconds: float,
    join_timeout_seconds: float,
) -> AsyncIterator[UvicornWebuiThread]:
    """The webui served on a thread built anew, its latest thread stopped at the exit."""
    first = await _started(
        app_scope,
        address=address,
        start_timeout_seconds=start_timeout_seconds,
        join_timeout_seconds=join_timeout_seconds,
    )
    webui_thread = UvicornWebuiThread(
        first,
        app_scope=app_scope,
        address=address,
        start_timeout_seconds=start_timeout_seconds,
        join_timeout_seconds=join_timeout_seconds,
    )
    try:
        yield webui_thread
    finally:
        await webui_thread.stop()


async def _started(
    app_scope: AppScope,
    *,
    address: tuple[str, int],
    start_timeout_seconds: float,
    join_timeout_seconds: float,
) -> UvicornServerThread:
    """A thread built anew, started; a port held elsewhere leaves it ended, which its watch
    finds."""
    thread = UvicornServerThread(
        app_scope,
        address=address,
        start_timeout_seconds=start_timeout_seconds,
        join_timeout_seconds=join_timeout_seconds,
    )
    try:
        await thread.start()
    except BaseException:  # cut while it binds: the thread would serve on, held by nothing
        await thread.stop()
        raise
    return thread
