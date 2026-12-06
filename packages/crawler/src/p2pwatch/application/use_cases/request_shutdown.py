"""Requests the crawler's shutdown through its run state."""

from datetime import timedelta

from p2pwatch.application.ports.driven.last_resort_exit import LastResortExit
from p2pwatch.application.ports.driven.run_state_writer import RunStateWriter
from p2pwatch.application.ports.driving.shutdown_requester import ShutdownRequester


class RequestShutdown(ShutdownRequester):
    """Bounds the stop from the request: the last resort is armed before the call returns, the run
    state changing on the crawler's loop after it."""

    def __init__(
        self,
        run_state: RunStateWriter,
        *,
        last_resort_exit: LastResortExit,
        last_resort_delay: timedelta,
    ) -> None:
        self._run_state = run_state
        self._last_resort_exit = last_resort_exit
        self._last_resort_delay = last_resort_delay

    def request_shutdown(self) -> None:
        self._last_resort_exit.exit_after(self._last_resort_delay)
        self._run_state.set_shutdown_requested()
