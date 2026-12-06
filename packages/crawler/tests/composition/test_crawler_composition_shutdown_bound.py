"""The composition's stop: its bound, armed at the request, fires as the shutdown deadline, and only
it; the last resort, armed at the request or at the run's error, exits the process its margin past
the deadline, in a child process, whatever holds it."""

import asyncio
import faulthandler
import logging
import os
import re
import signal
import socket
import sys
import tempfile
import threading
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from pathlib import Path
from typing import Protocol

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_run_state_store import AsyncioRunStateStore
from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from p2pwatch.adapters.driving.process.posix_process import PosixProcess
from p2pwatch.application.ports.driven.run_state_writer import RunStateWriter
from p2pwatch.application.use_cases.request_shutdown import RequestShutdown
from p2pwatch.composition.crawler_composition import (
    CrawlerComposition,
    last_resort_armed_on_exit,
    shutdown_bound,
)
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError
from tests.support.child_process import Scenario, run_in_a_child

# Far beyond the bound's own deadline: only a bound that never fires reaches it.
_WAIT_SECONDS = 5.0
# The children's: a loaded machine stalling a child up to 1.5 s past its deadline never exits it.
_CHILD_DEADLINE_SECONDS = 0.25
_CHILD_MARGIN_SECONDS = 1.75
_CHILD_EXIT_SECONDS = _CHILD_DEADLINE_SECONDS + _CHILD_MARGIN_SECONDS
_CHILD_LAST_RESORT_DELAY = timedelta(seconds=_CHILD_EXIT_SECONDS)
# A hang's, which only a bound that never exits waits out.
_HANG_SECONDS = 5 * _CHILD_EXIT_SECONDS
_SIGNAL_SECONDS = 0.1
_DEPLOY = Path(__file__).resolve().parents[4] / "deploy"
_LOGIN_CONFIG = f"""\
shutdown_deadline_seconds: {_CHILD_DEADLINE_SECONDS}
search:
  keywords: [keroro]
  backoff: {{{{base_seconds: 2.0, cap_seconds: 60.0, factor: 2.0, jitter_ratio: 0.0}}}}
amule_api_password: secret
catalog_db_path: {{directory}}/catalog.db
local_db_path: {{directory}}/local.db
"""
_EXIT_WITH_EVERY_STACK = r"Timeout \(0:00:02\)!\nThread 0x[0-9a-f]+ \(most recent call first\):\n"


@pytest.mark.asyncio
async def test_a_timeout_error_of_its_body_passes_through_as_it_is() -> None:
    run_state = AsyncioRunStateStore(loop=asyncio.get_running_loop())

    with pytest.raises(TimeoutError, match="an amuleapi bug"):
        async with shutdown_bound(deadline_seconds=_WAIT_SECONDS, run_state_reader=run_state):
            raise TimeoutError("an amuleapi bug")


@pytest.mark.asyncio
async def test_its_deadline_armed_at_the_request_cuts_the_body() -> None:
    run_state = AsyncioRunStateStore(loop=asyncio.get_running_loop())

    with pytest.raises(ShutdownDeadlineError, match=r"cut after 0\.01 s"):
        async with shutdown_bound(deadline_seconds=0.01, run_state_reader=run_state):
            run_state.set_shutdown_requested()
            await AsyncioMonotonicClock().sleep(timedelta(seconds=_WAIT_SECONDS))


def _child_exit_timer() -> FaulthandlerExitTimer:
    return FaulthandlerExitTimer(
        dump_traceback_later=faulthandler.dump_traceback_later,
        cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
        monotonic_clock=AsyncioMonotonicClock(),
        timeout=timedelta(minutes=5),
        beat=timedelta(seconds=10),
    )


def _child_run_state() -> AsyncioRunStateStore:
    return AsyncioRunStateStore(loop=asyncio.get_running_loop())


def _child_shutdown_requester(run_state: RunStateWriter) -> RequestShutdown:
    """As the node's, its last resort armed the deadline plus the margin away."""
    return RequestShutdown(
        run_state, last_resort_exit=_child_exit_timer(), last_resort_delay=_CHILD_LAST_RESORT_DELAY
    )


@asynccontextmanager
async def _child_bound() -> AsyncIterator[RequestShutdown]:
    """As the node's, armed at a request of the requester it yields."""
    run_state = _child_run_state()
    async with shutdown_bound(deadline_seconds=_CHILD_DEADLINE_SECONDS, run_state_reader=run_state):
        yield _child_shutdown_requester(run_state)


class _Bounded(Protocol):
    async def __call__(self) -> None: ...


@asynccontextmanager
async def _closing_after(seconds: float) -> AsyncIterator[None]:
    """A close nested in the bound, whose exit waits ``seconds`` on the loop."""
    try:
        yield
    finally:
        await AsyncioMonotonicClock().sleep(timedelta(seconds=seconds))


def _run(bounded: _Bounded) -> None:
    """Runs ``bounded``, writes the deadline's error if it raised one, then ends the process, the
    last resort with it."""
    try:
        asyncio.run(bounded())
    except ShutdownDeadlineError as error:
        print(error, file=sys.stderr)


def hold_the_main_thread_once_requested() -> None:
    async def holding() -> None:
        _child_shutdown_requester(_child_run_state()).request_shutdown()
        threading.Event().wait(_HANG_SECONDS)

    _run(holding)


def hold_the_main_thread_once_signalled() -> None:
    """As the start's synchronous steps past the loop's first turn, a real SIGTERM meanwhile."""

    async def holding() -> None:
        async with PosixProcess(_child_shutdown_requester(_child_run_state())):
            await AsyncioMonotonicClock().sleep(timedelta(0))
            threading.Timer(_SIGNAL_SECONDS, os.kill, (os.getpid(), signal.SIGTERM)).start()
            threading.Event().wait(_HANG_SECONDS)

    _run(holding)


def _signal_once_connected(listener: socket.socket) -> None:
    """Accepts the login's connection, raises SIGTERM, then keeps it open, never answering."""
    connection, _ = listener.accept()
    os.kill(os.getpid(), signal.SIGTERM)
    with connection:
        threading.Event().wait()


def stop_during_a_login_amuled_never_answers() -> None:
    """The node's start against an amuled that never answers, its client's phases outlasting the
    deadline and the last resort."""
    listener = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=_signal_once_connected, args=(listener,), daemon=True).start()
    with tempfile.TemporaryDirectory() as directory:
        config_path = Path(directory) / "crawler.yml"
        config_path.write_text(_LOGIN_CONFIG.format(directory=directory), encoding="utf-8")
        composition = CrawlerComposition(
            webui_address=("127.0.0.1", 0),
            amule_api_address=listener.getsockname(),
            env={},
            root_logger=logging.Logger("root"),
            amule_api_timeout_seconds=_HANG_SECONDS,
        )

        async def crawling() -> None:
            await composition.run_crawler(
                config_path=config_path,
                targets_path=_DEPLOY / "targets.yml",
                matcher_path=_DEPLOY / "matcher.yml",
            )

        _run(crawling)


def hang_a_close_once_the_body_raised() -> None:
    async def raising() -> None:
        with suppress(RuntimeError):
            async with (
                _closing_after(_HANG_SECONDS),
                last_resort_armed_on_exit(_child_exit_timer(), delay=_CHILD_LAST_RESORT_DELAY),
            ):
                raise RuntimeError("a bug of the run")

    _run(raising)


def hold_a_thread_of_asyncio_s_executor_once_closed_in_time() -> None:
    async def in_time() -> None:
        async with _child_bound() as shutdown_requester, _closing_after(0):
            shutdown_requester.request_shutdown()
            asyncio.get_running_loop().run_in_executor(None, threading.Event().wait, _HANG_SECONDS)

    _run(in_time)


def hold_a_thread_of_another_pool_once_closed_in_time() -> None:
    """As apprise sends, in pools of its own, which the interpreter's exit joins."""

    async def in_time() -> None:
        async with _child_bound() as shutdown_requester, _closing_after(0):
            shutdown_requester.request_shutdown()
            ThreadPoolExecutor(max_workers=1).submit(threading.Event().wait, _HANG_SECONDS)

    _run(in_time)


def hang_an_exit_once_the_deadline_cut_another() -> None:
    async def hanging() -> None:
        async with (
            _child_bound() as shutdown_requester,
            _closing_after(_HANG_SECONDS),
            _closing_after(_HANG_SECONDS),
        ):
            shutdown_requester.request_shutdown()

    _run(hanging)


def hang_an_exit_once_the_deadline_cut_the_body() -> None:
    async def hanging() -> None:
        async with _child_bound() as shutdown_requester, _closing_after(_HANG_SECONDS):
            shutdown_requester.request_shutdown()
            await AsyncioMonotonicClock().sleep(timedelta(seconds=_HANG_SECONDS))

    _run(hanging)


def cut_an_exit_and_close_the_others_in_time() -> None:
    async def cut() -> None:
        async with (
            _child_bound() as shutdown_requester,
            _closing_after(0),
            _closing_after(_HANG_SECONDS),
            _closing_after(0),
        ):
            shutdown_requester.request_shutdown()

    _run(cut)


def end_the_body_in_time() -> None:
    async def in_time() -> None:
        async with _child_bound() as shutdown_requester, _closing_after(0):
            shutdown_requester.request_shutdown()

    _run(in_time)


def test_a_main_thread_held_once_requested_exits_1_past_the_margin_with_every_stack() -> None:
    child = run_in_a_child(hold_the_main_thread_once_requested)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr
    assert " in holding\n" in child.stderr


def test_a_sigterm_while_the_start_holds_the_main_thread_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hold_the_main_thread_once_signalled)

    assert child.returncode == 1, child.stderr
    assert re.match(f"Shutdown requested: .*\n{_EXIT_WITH_EVERY_STACK}", child.stderr), child.stderr
    assert " in holding\n" in child.stderr


def test_a_close_hanging_once_the_body_raised_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hang_a_close_once_the_body_raised)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_a_stop_during_a_login_outlasting_the_deadline_is_cut_at_the_deadline_exit_0() -> None:
    child = run_in_a_child(stop_during_a_login_amuled_never_answers)

    assert child.returncode == 0, child.stderr
    assert child.stderr.endswith("\ncut after 0.25 s\n"), child.stderr


@pytest.mark.parametrize(
    "holding_a_thread",
    [
        hold_a_thread_of_asyncio_s_executor_once_closed_in_time,
        hold_a_thread_of_another_pool_once_closed_in_time,
    ],
)
def test_a_thread_held_once_closed_in_time_exits_1_past_the_margin(
    holding_a_thread: Scenario,
) -> None:
    child = run_in_a_child(holding_a_thread)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_an_exit_hanging_once_the_deadline_cut_another_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hang_an_exit_once_the_deadline_cut_another)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_an_exit_hanging_once_the_deadline_cut_the_body_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hang_an_exit_once_the_deadline_cut_the_body)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr


def test_a_deadline_cutting_one_exit_the_others_closing_in_time_exits_0() -> None:
    child = run_in_a_child(cut_an_exit_and_close_the_others_in_time)

    assert (child.returncode, child.stderr) == (0, "cut after 0.25 s\n")


def test_a_body_ending_in_time_exits_0() -> None:
    child = run_in_a_child(end_the_body_in_time)

    assert (child.returncode, child.stderr) == (0, "")
