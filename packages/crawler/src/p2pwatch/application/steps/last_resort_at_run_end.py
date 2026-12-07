"""``LastResortAtRunEnd``: the stop's last resort, armed once the run ends, however it ends."""

from datetime import timedelta

from p2pwatch.application.ports.driven.last_resort_exit import LastResortExit


class LastResortAtRunEnd:
    """Arms ``last_resort_exit`` for ``delay`` once its body ends, whichever way: the closes of a
    run ended by an error are bounded from it."""

    def __init__(self, last_resort_exit: LastResortExit, *, delay: timedelta) -> None:
        self._last_resort_exit = last_resort_exit
        self._delay = delay

    async def __aenter__(self) -> None:
        """Arms nothing: the run itself is bounded only from the shutdown's request."""

    async def __aexit__(self, *_exc_info: object) -> None:
        self._last_resort_exit.exit_after(self._delay)
