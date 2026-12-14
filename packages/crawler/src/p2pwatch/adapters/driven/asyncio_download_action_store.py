"""``AsyncioDownloadActionStore``: the operator's actions on a download, such as a retry the
webui's thread records, pending in memory until the crawler's download round takes them: those
left at a stop are lost."""

import asyncio
import threading

from p2pwatch.application.ports.driven.download_action_reader import DownloadActionReader
from p2pwatch.application.ports.driven.download_action_writer import DownloadActionWriter
from p2pwatch.domain.download.action import DownloadAction


class AsyncioDownloadActionStore(DownloadActionWriter, DownloadActionReader):
    """A lock over the pending actions and whether one was recorded since the latest wait
    returned; an ``asyncio.Event`` set on the loop a wait runs on wakes it to read them again."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending_actions: list[DownloadAction] = []
        self._recorded = False
        self._waiting_loop: asyncio.AbstractEventLoop | None = None
        self._recorded_on_the_loop = asyncio.Event()

    def record_action(self, action: DownloadAction) -> None:
        with self._lock:
            self._pending_actions.append(action)
            self._recorded = True
            waiting_loop = self._waiting_loop
        if waiting_loop is not None:
            waiting_loop.call_soon_threadsafe(self._recorded_on_the_loop.set)

    def set_action_taken(self, action: DownloadAction) -> None:
        with self._lock:
            self._pending_actions.remove(action)

    def read_pending_actions(self) -> tuple[DownloadAction, ...]:
        with self._lock:
            return tuple(self._pending_actions)

    async def wait_until_action_recorded(self) -> None:
        # A set left by a record this wait already read wakes it for nothing: it waits again.
        while True:
            with self._lock:
                self._waiting_loop = asyncio.get_running_loop()
                if self._recorded:
                    self._recorded = False
                    return
                self._recorded_on_the_loop.clear()
            await self._recorded_on_the_loop.wait()
