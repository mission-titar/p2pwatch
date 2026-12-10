"""``PosixProcess``: the crawler's process and its two signals."""

import asyncio
import os
import signal
from contextlib import suppress
from typing import Self

from p2pwatch.application.ports.driving.request_shutdown_use_case import RequestShutdownUseCase

_SIGNALS = (signal.SIGINT, signal.SIGTERM)


def _write_progress(message: str) -> None:
    """Human shutdown line on stderr, outside logging: ``os.write`` takes no lock, so a plain
    handler can write it at any bytecode, mid-``print`` included; lost once stderr has no reader."""
    with suppress(OSError):
        os.write(2, f"{message}\n".encode())


class PosixProcess:
    """A first SIGINT or SIGTERM requests the shutdown, a second exits 1: one plain handler for
    the whole run, run at the main thread's next bytecode, whatever holds the event loop."""

    def __init__(self, request_shutdown_use_case: RequestShutdownUseCase) -> None:
        self._request_shutdown_use_case = request_shutdown_use_case
        self._signal_count = 0

    async def __aenter__(self) -> Self:
        self._loop = asyncio.get_running_loop()
        for signal_number in _SIGNALS:
            signal.signal(signal_number, self._on_signal)
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        signal.signal(signal.SIGINT, signal.default_int_handler)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)

    def is_signalled(self) -> bool:
        """Whether a signal requested the shutdown, set by its handler: the databases' opening
        reads it, the shutdown request taking effect only at the loop's next turn."""
        return self._signal_count > 0

    def _on_signal(self, *_signal_and_frame: object) -> None:
        self._signal_count += 1
        if self._signal_count == 1:
            _write_progress("Shutdown requested: stopping, clean close… (Ctrl-C again to force)")
            # Callable from a plain handler: the shutdown request is scheduled on the loop.
            self._request_shutdown_use_case.request_shutdown()
        else:
            _write_progress("Forced shutdown.")
            # On the loop, never here: sqlite3 swallows an exit raised inside a progress handler.
            self._loop.call_soon_threadsafe(_exit_forced)


def _exit_forced() -> None:
    raise SystemExit(1)
