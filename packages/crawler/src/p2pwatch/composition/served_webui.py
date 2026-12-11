"""The webui as the node serves it: on its latest thread, each built anew with a new app and new
read connections, relaunched once its watch finds it ended."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import UvicornServerThread

WEBUI_START_TIMEOUT_SECONDS = 5.0
# uvicorn polls ``should_exit`` every 0.1 s, so the join normally returns well within its bound.
WEBUI_JOIN_TIMEOUT_SECONDS = 5.0


class WebuiThreadBuilder(Protocol):
    def __call__(self) -> UvicornServerThread: ...


async def _started(build_thread: WebuiThreadBuilder) -> UvicornServerThread:
    """A thread built anew, started; a port held elsewhere leaves it ended, which its watch
    finds."""
    thread = build_thread()
    try:
        await thread.start()
    except BaseException:  # cut while it binds: the thread would serve on, held by nothing
        await thread.stop()
        raise
    return thread


class ServedWebui:
    """The webui serving on its latest thread."""

    def __init__(self, first: UvicornServerThread, *, build_thread: WebuiThreadBuilder) -> None:
        self._latest = first
        self._build_thread = build_thread

    def is_alive(self) -> bool:
        """Whether its latest thread still runs."""
        return self._latest.is_alive()

    async def relaunch(self) -> None:
        """Stops its latest thread, then serves the webui on one built anew."""
        await self._latest.stop()
        self._latest = await _started(self._build_thread)

    async def stop(self) -> None:
        """Stops its latest thread."""
        await self._latest.stop()


@asynccontextmanager
async def serve_webui(build_thread: WebuiThreadBuilder) -> AsyncIterator[ServedWebui]:
    """The webui served on a thread built anew, its latest thread stopped at the exit."""
    webui = ServedWebui(await _started(build_thread), build_thread=build_thread)
    try:
        yield webui
    finally:
        await webui.stop()
