"""``AsyncioShutdownRequestStore``: the shutdown request, set at once from a signal's handler or
any thread, its wait on the crawler's loop."""

import asyncio

from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.application.ports.driven.shutdown_request_writer import ShutdownRequestWriter


class AsyncioShutdownRequestStore(ShutdownRequestWriter, ShutdownRequestReader):
    """A plain attribute the request sets at once, then an ``asyncio.Event`` set on the loop a wait
    runs on; no lock, which a signal's handler could wait on in the thread holding it."""

    def __init__(self) -> None:
        self._requested = False
        self._waiting_loop: asyncio.AbstractEventLoop | None = None
        self._requested_on_the_loop = asyncio.Event()

    def set_shutdown_requested(self) -> None:
        self._requested = True
        waiting_loop = self._waiting_loop
        if waiting_loop is not None:
            waiting_loop.call_soon_threadsafe(self._requested_on_the_loop.set)

    def is_shutdown_requested(self) -> bool:
        return self._requested

    async def wait_until_shutdown_requested(self) -> None:
        self._waiting_loop = asyncio.get_running_loop()
        # Each side writes its own attribute before reading the other's: no wake is lost.
        if self._requested:
            return
        await self._requested_on_the_loop.wait()
