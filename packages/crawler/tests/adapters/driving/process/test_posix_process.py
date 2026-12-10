"""A first signal requests the shutdown, a second exits; while the start holds the event loop, a
flag says it at once; on exit, the signals are given back."""

import asyncio
import os
import signal
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass

import pytest

from p2pwatch.adapters.driving.process.posix_process import PosixProcess
from tests.fakes.application.services.fake_request_shutdown_use_case import (
    FakeRequestShutdownUseCase,
)

_TEN_THOUSAND_STEPS = (
    "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r WHERE x < 10000)"
    " SELECT count(*) FROM r"
)
_REQUESTED = "Shutdown requested: stopping, clean close… (Ctrl-C again to force)"


async def _let_the_loop_run() -> None:
    """Returns once the loop has run the callbacks scheduled before this call."""
    loop = asyncio.get_running_loop()
    ran = loop.create_future()
    loop.call_soon(ran.set_result, None)
    await ran


@pytest.mark.asyncio
@pytest.mark.parametrize("signal_number", [signal.SIGINT, signal.SIGTERM])
async def test_a_first_signal_requests_the_shutdown_and_says_how_to_force(
    *, signal_number: signal.Signals, capfd: pytest.CaptureFixture[str]
) -> None:
    request_shutdown_use_case = FakeRequestShutdownUseCase()

    async with PosixProcess(request_shutdown_use_case):
        signal.raise_signal(signal_number)
        await asyncio.wait_for(request_shutdown_use_case.requested.wait(), 1.0)

    assert capfd.readouterr().err == f"{_REQUESTED}\n"


@pytest.mark.asyncio
async def test_a_signal_is_handled_at_once_while_the_main_thread_holds_the_loop() -> None:
    request_shutdown_use_case = FakeRequestShutdownUseCase()

    async with PosixProcess(request_shutdown_use_case) as process:
        await _let_the_loop_run()  # past the loop's first turn
        assert not process.is_signalled()
        signal.raise_signal(signal.SIGTERM)
        # Read before any await, the main thread still holding the loop.
        requested_at_once = (process.is_signalled(), list(request_shutdown_use_case.calls))

    assert requested_at_once == (True, ["request_shutdown"])


@contextmanager
def _stderr_without_reader() -> Iterator[None]:
    """fd 2 a pipe whose reader has gone, as once a ``| head`` reading the node has ended."""
    kept = os.dup(2)
    reader, writer = os.pipe()
    os.close(reader)
    os.dup2(writer, 2)
    os.close(writer)
    try:
        yield
    finally:
        os.dup2(kept, 2)
        os.close(kept)


@pytest.mark.asyncio
async def test_a_signal_raises_nothing_once_stderr_has_no_reader() -> None:
    request_shutdown_use_case = FakeRequestShutdownUseCase()
    raised: list[OSError] = []

    with _stderr_without_reader():
        async with PosixProcess(request_shutdown_use_case):
            try:
                signal.raise_signal(signal.SIGTERM)
            except OSError as error:
                raised.append(error)

    assert (raised, request_shutdown_use_case.calls) == ([], ["request_shutdown"])


async def _signal_twice(steps: list[str]) -> None:
    async with PosixProcess(FakeRequestShutdownUseCase()):
        await _let_the_loop_run()
        signal.raise_signal(signal.SIGTERM)
        signal.raise_signal(signal.SIGINT)
        # Raised in the handler, the exit would preempt any synchronous function here.
        steps.append("after the second signal")
        await asyncio.wait_for(asyncio.Event().wait(), 1.0)  # only the forced exit ends it


def test_a_second_signal_raises_nothing_in_its_handler_then_forces_the_exit_on_the_loop(
    capfd: pytest.CaptureFixture[str],
) -> None:
    steps: list[str] = []

    # The exit escapes the event loop itself, so it is caught around ``asyncio.run``.
    with pytest.raises(SystemExit) as raised:
        asyncio.run(_signal_twice(steps))

    assert (raised.value.code, steps) == (1, ["after the second signal"])
    assert capfd.readouterr().err == f"{_REQUESTED}\nForced shutdown.\n"


class _SecondSignalOnce:
    """A progress handler raising SIGINT at its first call, interrupting nothing."""

    def __init__(self) -> None:
        self._sent = False

    def __call__(self) -> bool:
        if not self._sent:
            self._sent = True
            signal.raise_signal(signal.SIGINT)
        return False


@dataclass(kw_only=True)
class _SignalTwiceTheSecondInsideAStatement:
    """Signals twice, the second from a statement's progress handler, its rows kept in ``count``."""

    count: int | None = None

    async def __call__(self) -> None:
        async with PosixProcess(FakeRequestShutdownUseCase()):
            signal.raise_signal(signal.SIGTERM)
            with closing(sqlite3.connect(":memory:")) as connection:
                # sqlite3 would swallow an exit raised there as the statement's interruption.
                connection.set_progress_handler(_SecondSignalOnce(), 100)
                self.count = connection.execute(_TEN_THOUSAND_STEPS).fetchone()[0]
            await asyncio.wait_for(asyncio.Event().wait(), 1.0)  # only the forced exit ends it


def test_a_second_signal_inside_a_progress_handler_raises_nothing_there_then_forces_the_exit(
    capfd: pytest.CaptureFixture[str],
) -> None:
    signalling = _SignalTwiceTheSecondInsideAStatement()

    with pytest.raises(SystemExit) as raised:
        asyncio.run(signalling())

    assert raised.value.code == 1
    assert signalling.count == 10000
    assert capfd.readouterr().err == f"{_REQUESTED}\nForced shutdown.\n"


@pytest.mark.asyncio
async def test_on_exit_the_signals_get_their_default_handlers_back() -> None:
    async with PosixProcess(FakeRequestShutdownUseCase()):
        assert signal.getsignal(signal.SIGINT) is not signal.default_int_handler
        assert signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL

    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
    assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL
