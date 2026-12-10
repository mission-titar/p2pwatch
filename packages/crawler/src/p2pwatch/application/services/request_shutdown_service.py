"""Requests the crawler's shutdown through its ``ShutdownRequestWriter``."""

from datetime import timedelta

from p2pwatch.application.ports.driven.last_resort_exit import LastResortExit
from p2pwatch.application.ports.driven.shutdown_request_writer import ShutdownRequestWriter
from p2pwatch.application.ports.driving.request_shutdown_use_case import RequestShutdownUseCase


class RequestShutdownService(RequestShutdownUseCase):
    """Bounds the stop from the request: the last resort is armed before the call returns, the
    shutdown request set on the crawler's loop after it."""

    def __init__(
        self,
        shutdown_request: ShutdownRequestWriter,
        *,
        last_resort_exit: LastResortExit,
        last_resort_delay: timedelta,
    ) -> None:
        self._shutdown_request = shutdown_request
        self._last_resort_exit = last_resort_exit
        self._last_resort_delay = last_resort_delay

    def request_shutdown(self) -> None:
        self._last_resort_exit.exit_after(self._last_resort_delay)
        self._shutdown_request.set_shutdown_requested()
