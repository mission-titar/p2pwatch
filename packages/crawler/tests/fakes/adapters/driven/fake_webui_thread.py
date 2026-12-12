import asyncio

from p2pwatch.application.ports.driven.webui_thread import WebuiThread


class FakeWebuiThread(WebuiThread):
    """The webui's thread, running until the test ends it; each relaunch serves it on a thread
    built anew, ended at once, its port held elsewhere, unless ``relaunched_threads_serve``."""

    def __init__(self, *, relaunched_threads_serve: bool = True) -> None:
        self.alive = True
        self.relaunched_at: list[float] = []
        self._relaunched_threads_serve = relaunched_threads_serve

    def is_alive(self) -> bool:
        return self.alive

    def end(self) -> None:
        self.alive = False

    async def relaunch(self) -> None:
        self.relaunched_at.append(asyncio.get_running_loop().time())
        self.alive = self._relaunched_threads_serve
