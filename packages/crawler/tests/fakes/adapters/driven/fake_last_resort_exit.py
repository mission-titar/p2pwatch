from datetime import timedelta
from typing import Protocol

from p2pwatch.application.ports.driven.last_resort_exit import LastResortExit


class Arming(Protocol):
    def __call__(self, delay: timedelta, /) -> None: ...


class FakeLastResortExit(LastResortExit):
    """Exits nothing; calls ``on_arming`` with each call's delay."""

    def __init__(self, *, on_arming: Arming) -> None:
        self._on_arming = on_arming

    def exit_after(self, delay: timedelta) -> None:
        self._on_arming(delay)
