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
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager, suppress
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_shutdown_deadline import AsyncioShutdownDeadline
from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from p2pwatch.adapters.driving.process.posix_process import PosixProcess
from p2pwatch.application.ports.driven.shutdown_request_writer import ShutdownRequestWriter
from p2pwatch.application.services.request_shutdown_service import RequestShutdownService
from p2pwatch.application.steps.last_resort_at_run_end import LastResortAtRunEnd
from p2pwatch.composition.crawler_composition import CrawlerComposition
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError
from tests.support.child_process import Scenario, run_in_a_child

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


def _child_exit_timer() -> FaulthandlerExitTimer:
    return FaulthandlerExitTimer(
        dump_traceback_later=faulthandler.dump_traceback_later,
        cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
        monotonic_clock=AsyncioMonotonicClock(),
        timeout=timedelta(minutes=5),
        beat=timedelta(seconds=10),
    )


def _child_shutdown_request() -> AsyncioShutdownRequestStore:
    return AsyncioShutdownRequestStore()


def _child_request_shutdown_service(
    shutdown_request: ShutdownRequestWriter,
) -> RequestShutdownService:
    """As the node's, its last resort armed the deadline plus the margin away."""
    return RequestShutdownService(
        shutdown_request,
        last_resort_exit=_child_exit_timer(),
        last_resort_delay=_CHILD_LAST_RESORT_DELAY,
    )


@asynccontextmanager
async def _child_bound() -> AsyncIterator[RequestShutdownService]:
    """As the node's, armed at a request of the service it yields."""
    shutdown_request = _child_shutdown_request()
    async with AsyncioShutdownDeadline(
        deadline_seconds=_CHILD_DEADLINE_SECONDS, shutdown_request_reader=shutdown_request
    ):
        yield _child_request_shutdown_service(shutdown_request)


@asynccontextmanager
async def _closing_after(seconds: float) -> AsyncIterator[None]:
    """A close nested in the bound, whose exit waits ``seconds`` on the loop."""
    try:
        yield
    finally:
        await AsyncioMonotonicClock().sleep(timedelta(seconds=seconds))


@contextmanager
def _writing_the_deadline_s_error() -> Iterator[None]:
    """Writes the deadline's error if its body raised one, then lets the process end, the last
    resort with it."""
    try:
        yield
    except ShutdownDeadlineError as error:
        print(error, file=sys.stderr)


async def _holding_once_requested() -> None:
    _child_request_shutdown_service(_child_shutdown_request()).request_shutdown()
    threading.Event().wait(_HANG_SECONDS)


def hold_the_main_thread_once_requested() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_holding_once_requested())


async def _holding_once_signalled() -> None:
    async with PosixProcess(_child_request_shutdown_service(_child_shutdown_request())):
        await AsyncioMonotonicClock().sleep(timedelta(0))
        threading.Timer(_SIGNAL_SECONDS, os.kill, (os.getpid(), signal.SIGTERM)).start()
        threading.Event().wait(_HANG_SECONDS)


def hold_the_main_thread_once_signalled() -> None:
    """As the start's synchronous steps past the loop's first turn, a real SIGTERM meanwhile."""
    with _writing_the_deadline_s_error():
        asyncio.run(_holding_once_signalled())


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
            config_path=config_path,
            targets_path=_DEPLOY / "targets.yml",
            matcher_path=_DEPLOY / "matcher.yml",
            webui_address=("127.0.0.1", 0),
            amule_api_address=listener.getsockname(),
            env={},
            root_logger=logging.Logger("root"),
            amule_api_timeout_seconds=_HANG_SECONDS,
        )
        with _writing_the_deadline_s_error():
            asyncio.run(composition.run())


async def _raising_under_a_hanging_close() -> None:
    with suppress(RuntimeError):
        async with (
            _closing_after(_HANG_SECONDS),
            LastResortAtRunEnd(_child_exit_timer(), delay=_CHILD_LAST_RESORT_DELAY),
        ):
            raise RuntimeError("a bug of the run")


def hang_a_close_once_the_body_raised() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_raising_under_a_hanging_close())


async def _holding_a_thread_of_asyncio_s_executor() -> None:
    async with _child_bound() as request_shutdown_service, _closing_after(0):
        request_shutdown_service.request_shutdown()
        asyncio.get_running_loop().run_in_executor(None, threading.Event().wait, _HANG_SECONDS)


def hold_a_thread_of_asyncio_s_executor_once_closed_in_time() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_holding_a_thread_of_asyncio_s_executor())


async def _holding_a_thread_of_another_pool() -> None:
    async with _child_bound() as request_shutdown_service, _closing_after(0):
        request_shutdown_service.request_shutdown()
        ThreadPoolExecutor(max_workers=1).submit(threading.Event().wait, _HANG_SECONDS)


def hold_a_thread_of_another_pool_once_closed_in_time() -> None:
    """As apprise sends, in pools of its own, which the interpreter's exit joins."""
    with _writing_the_deadline_s_error():
        asyncio.run(_holding_a_thread_of_another_pool())


async def _hanging_two_closes() -> None:
    async with (
        _child_bound() as request_shutdown_service,
        _closing_after(_HANG_SECONDS),
        _closing_after(_HANG_SECONDS),
    ):
        request_shutdown_service.request_shutdown()


def hang_an_exit_once_the_deadline_cut_another() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_hanging_two_closes())


async def _hanging_the_body_and_its_close() -> None:
    async with _child_bound() as request_shutdown_service, _closing_after(_HANG_SECONDS):
        request_shutdown_service.request_shutdown()
        await AsyncioMonotonicClock().sleep(timedelta(seconds=_HANG_SECONDS))


def hang_an_exit_once_the_deadline_cut_the_body() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_hanging_the_body_and_its_close())


async def _hanging_one_close_of_three() -> None:
    async with (
        _child_bound() as request_shutdown_service,
        _closing_after(0),
        _closing_after(_HANG_SECONDS),
        _closing_after(0),
    ):
        request_shutdown_service.request_shutdown()


def cut_an_exit_and_close_the_others_in_time() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_hanging_one_close_of_three())


async def _ending_in_time() -> None:
    async with _child_bound() as request_shutdown_service, _closing_after(0):
        request_shutdown_service.request_shutdown()


def end_the_body_in_time() -> None:
    with _writing_the_deadline_s_error():
        asyncio.run(_ending_in_time())


def test_a_main_thread_held_once_requested_exits_1_past_the_margin_with_every_stack() -> None:
    child = run_in_a_child(hold_the_main_thread_once_requested)

    assert child.returncode == 1, child.stderr
    assert re.match(_EXIT_WITH_EVERY_STACK, child.stderr), child.stderr
    assert " in _holding_once_requested\n" in child.stderr


def test_a_sigterm_while_the_start_holds_the_main_thread_exits_1_past_the_margin() -> None:
    child = run_in_a_child(hold_the_main_thread_once_signalled)

    assert child.returncode == 1, child.stderr
    assert re.match(f"Shutdown requested: .*\n{_EXIT_WITH_EVERY_STACK}", child.stderr), child.stderr
    assert " in _holding_once_signalled\n" in child.stderr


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
