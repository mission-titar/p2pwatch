"""``UvicornWebuiThread``: the webui served by uvicorn on its latest thread, each built anew with a
new app, relaunched once its watch finds it ended."""

from typing import Self

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import (
    AppScope,
    UvicornServerThread,
)
from p2pwatch.application.ports.driven.webui_thread import WebuiThread


class UvicornWebuiThread(WebuiThread):
    """Serves the webui on a thread built anew at its entry and at each relaunch, the latest
    stopped first, and at its exit."""

    # Bound at its entry, then at each relaunch.
    _latest: UvicornServerThread

    def __init__(
        self,
        app_scope: AppScope,
        *,
        address: tuple[str, int],
        start_timeout_seconds: float,
        join_timeout_seconds: float,
    ) -> None:
        self._app_scope = app_scope
        self._address = address
        self._start_timeout_seconds = start_timeout_seconds
        self._join_timeout_seconds = join_timeout_seconds

    async def __aenter__(self) -> Self:
        self._latest = await self._started()
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        await self._latest.stop()

    def is_alive(self) -> bool:
        return self._latest.is_alive()

    async def relaunch(self) -> None:
        await self._latest.stop()
        self._latest = await self._started()

    async def _started(self) -> UvicornServerThread:
        """A thread built anew, started; a port held elsewhere leaves it ended, which its watch
        finds."""
        thread = UvicornServerThread(
            self._app_scope,
            address=self._address,
            start_timeout_seconds=self._start_timeout_seconds,
            join_timeout_seconds=self._join_timeout_seconds,
        )
        try:
            await thread.start()
        except BaseException:  # cut while it binds: the thread would serve on, held by nothing
            await thread.stop()
            raise
        return thread
