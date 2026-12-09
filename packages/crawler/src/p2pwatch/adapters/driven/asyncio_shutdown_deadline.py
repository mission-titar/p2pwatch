"""``AsyncioShutdownDeadline``: the shutdown's deadline, on asyncio's timer and its loop's time."""

import asyncio
from types import TracebackType

from p2pwatch.application.ports.driven.shutdown_request_reader import ShutdownRequestReader
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError


class AsyncioShutdownDeadline:
    """Cuts its body ``deadline_seconds`` after the shutdown is requested, by
    ``ShutdownDeadlineError``: the run's closes, or a step of the start such as the login."""

    def __init__(
        self, *, deadline_seconds: float, shutdown_request_reader: ShutdownRequestReader
    ) -> None:
        self._deadline_seconds = deadline_seconds
        self._shutdown_request_reader = shutdown_request_reader
        # Disarmed: the steady state is unbounded.
        self._timeout = asyncio.timeout(None)

    async def __aenter__(self) -> None:
        await self._timeout.__aenter__()
        self._arming = asyncio.create_task(self._arm_when_requested())

    async def __aexit__(  # noqa: PLR0917
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._arming.cancel()
        try:
            await self._timeout.__aexit__(exc_type, exc, traceback)
        except TimeoutError as error:  # asyncio's timer raises it only once it cut the body
            raise self._cut() from error
        # The body's own, raised once the cut fired, still ends the stop as the deadline's.
        if isinstance(exc, TimeoutError) and self._timeout.expired():
            raise self._cut() from exc

    def _cut(self) -> ShutdownDeadlineError:
        return ShutdownDeadlineError(f"cut after {self._deadline_seconds:g} s")

    async def _arm_when_requested(self) -> None:
        await self._shutdown_request_reader.wait_until_shutdown_requested()
        self._timeout.reschedule(asyncio.get_running_loop().time() + self._deadline_seconds)
