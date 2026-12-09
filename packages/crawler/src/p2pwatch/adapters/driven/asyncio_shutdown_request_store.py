"""``AsyncioShutdownRequestStore``: the shutdown request on the crawler loop's events, made from
any thread.

The webui handlers run on the webui thread + loop; the store's ``asyncio.Event``s belong to the
crawler's MAIN loop. The load-bearing primitive is ``loop.call_soon_threadsafe``:
``asyncio.Event.set()``/``.clear()`` are NOT safe to call directly from another thread (they may
need to wake waiters scheduled on the crawler loop, and the events are affine to that loop), so
every change is SCHEDULED to run ON the crawler loop thread. The call returns immediately; the
change happens on the next crawler loop tick.
"""

import asyncio

from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.application.ports.driven.shutdown_request_writer import ShutdownRequestWriter


class AsyncioShutdownRequestStore(ShutdownRequestWriter, ShutdownRequestReader):
    """Forwards each change onto the crawler loop via ``call_soon_threadsafe``.

    ``shutdown_requested`` is the graceful-shutdown signal, clear at start.
    """

    def __init__(self, *, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._shutdown_requested = asyncio.Event()

    def set_shutdown_requested(self) -> None:
        self._loop.call_soon_threadsafe(self._shutdown_requested.set)

    def is_shutdown_requested(self) -> bool:
        """A read, safe from another thread: ``is_set`` only returns a flag."""
        return self._shutdown_requested.is_set()

    async def wait_until_shutdown_requested(self) -> None:
        await self._shutdown_requested.wait()
