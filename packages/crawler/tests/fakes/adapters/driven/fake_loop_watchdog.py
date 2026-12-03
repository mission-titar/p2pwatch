from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

from p2pwatch.application.ports.driven.loop_watchdog import LoopWatchdog


class Step(Protocol):
    def __call__(self, name: str) -> None: ...


class FakeLoopWatchdog(LoopWatchdog):
    """Watches nothing; calls ``on_step`` with ``watchdog armed``, then ``watchdog disarmed``."""

    def __init__(self, *, on_step: Step) -> None:
        self._on_step = on_step

    @contextmanager
    def exit_if_the_loop_freezes(self) -> Iterator[None]:
        self._on_step("watchdog armed")
        try:
            yield
        finally:
            self._on_step("watchdog disarmed")
