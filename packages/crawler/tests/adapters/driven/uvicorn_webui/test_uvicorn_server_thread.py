import asyncio
import logging
import socket
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import (
    AppScope,
    UvicornServerThread,
)
from p2pwatch.domain.store_error import StoreError
from tests.fakes.adapters.driven.fake_app_scope import FakeAppScope

_LOGGER = "p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread"


async def _ok(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def _webui_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == "webui"]


class _AppScopeFailingAtItsEntry(AppScope):
    @contextmanager
    def open_app(self) -> Iterator[Starlette]:
        raise StoreError("unable to open database file")
        yield Starlette()


@pytest.mark.asyncio
async def test_start_serves_the_app_on_the_port_bound_and_stop_ends_the_thread(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(routes=[Route("/", _ok)])),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        await server_thread.start()
    host, port = server_thread.bound_address
    try:
        async with httpx.AsyncClient() as http:
            response = await http.get(f"http://{host}:{port}/")
    finally:
        await server_thread.stop()
    assert (host, response.text) == ("127.0.0.1", "ok")
    assert port != 0
    assert f"webui serving on 127.0.0.1:{port} (own thread)" in caplog.messages
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_its_thread_is_alive_while_it_serves_and_no_more_once_stopped() -> None:
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(routes=[Route("/", _ok)])),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )
    await server_thread.start()
    alive_while_serving = server_thread.is_alive()

    await server_thread.stop()

    assert (alive_while_serving, server_thread.is_alive()) == (True, False)


@pytest.mark.asyncio
async def test_the_access_log_leaves_out_the_metrics_scrapes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(routes=[Route("/", _ok), Route("/metrics", _ok)])),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )
    # uvicorn's access logger does not propagate: caplog reads it through a handler of its own.
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.addHandler(caplog.handler)
    try:
        await server_thread.start()
        host, port = server_thread.bound_address
        async with httpx.AsyncClient() as http:
            await http.get(f"http://{host}:{port}/metrics")
            await http.get(f"http://{host}:{port}/")
        await server_thread.stop()
    finally:
        access_logger.removeHandler(caplog.handler)
    access_lines = [
        record.getMessage().split(" - ")[1]
        for record in caplog.records
        if record.name == "uvicorn.access"
    ]
    assert access_lines == ['"GET / HTTP/1.1" 200']


@pytest.mark.asyncio
async def test_a_port_already_bound_ends_its_thread_without_raising(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        server_thread = UvicornServerThread(
            FakeAppScope(Starlette()),
            address=holder.getsockname(),
            start_timeout_seconds=5.0,
            join_timeout_seconds=5.0,
        )
        with caplog.at_level(logging.INFO, logger=_LOGGER):
            await server_thread.start()
        await server_thread.stop()
    assert caplog.messages == ["webui thread ended on an error"]
    assert "address already in use" in caplog.text
    assert _webui_threads() == []


@dataclass(frozen=True, kw_only=True)
class _StartupHeld:
    """A lifespan whose startup waits for ``released``."""

    released: threading.Event

    @asynccontextmanager
    async def __call__(self, app: Starlette) -> AsyncIterator[None]:
        await asyncio.to_thread(self.released.wait)
        yield


@pytest.mark.asyncio
async def test_a_server_that_does_not_start_in_time_is_logged_not_serving(
    caplog: pytest.LogCaptureFixture,
) -> None:
    released = threading.Event()
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(lifespan=_StartupHeld(released=released))),
        address=("127.0.0.1", 0),
        start_timeout_seconds=0.05,
        join_timeout_seconds=5.0,
    )
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        await server_thread.start()
    released.set()
    await server_thread.stop()
    assert caplog.messages == ["webui not serving: uvicorn did not start within 0.05 s"]
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_stopping_a_thread_never_started_does_nothing() -> None:
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(routes=[Route("/", _ok)])),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )

    await server_thread.stop()

    assert (server_thread.is_alive(), _webui_threads()) == (False, [])


@dataclass(frozen=True, kw_only=True)
class _ShutdownHeld:
    """A lifespan whose shutdown waits for ``released``."""

    released: threading.Event

    @asynccontextmanager
    async def __call__(self, app: Starlette) -> AsyncIterator[None]:
        yield
        await asyncio.to_thread(self.released.wait)


@pytest.mark.asyncio
async def test_stop_gives_up_on_a_server_that_does_not_end_within_its_join_timeout() -> None:
    released = threading.Event()
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(lifespan=_ShutdownHeld(released=released))),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=0.05,
    )
    await server_thread.start()
    await server_thread.stop()
    still_serving = _webui_threads()
    released.set()
    for thread in still_serving:
        thread.join(timeout=5.0)
    assert len(still_serving) == 1


@asynccontextmanager
async def _failing_startup(app: Starlette) -> AsyncIterator[None]:
    raise RuntimeError("startup refused")
    yield


@pytest.mark.asyncio
async def test_a_failing_lifespan_ends_its_thread_without_raising(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server_thread = UvicornServerThread(
        FakeAppScope(Starlette(lifespan=_failing_startup)),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        await server_thread.start()
    await server_thread.stop()
    assert caplog.messages == ["webui thread ended on an error"]
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_the_app_s_scope_is_entered_on_its_thread_and_left_after_its_stop() -> None:
    app_scope = FakeAppScope(Starlette(routes=[Route("/", _ok)]))
    server_thread = UvicornServerThread(
        app_scope,
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )
    await server_thread.start()
    entered = list(app_scope.threads)
    await server_thread.stop()
    assert entered == [("enter", "webui")]
    assert app_scope.threads == [("enter", "webui"), ("exit", "webui")]


@pytest.mark.asyncio
async def test_the_app_s_scope_is_left_when_serving_fails() -> None:
    app_scope = FakeAppScope(Starlette())
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        server_thread = UvicornServerThread(
            app_scope,
            address=holder.getsockname(),
            start_timeout_seconds=5.0,
            join_timeout_seconds=5.0,
        )
        await server_thread.start()
        await server_thread.stop()
    assert app_scope.threads == [("enter", "webui"), ("exit", "webui")]


@pytest.mark.asyncio
async def test_an_app_scope_failing_at_its_entry_ends_its_thread_and_its_start_at_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server_thread = UvicornServerThread(
        _AppScopeFailingAtItsEntry(),
        address=("127.0.0.1", 0),
        start_timeout_seconds=5.0,
        join_timeout_seconds=5.0,
    )
    with caplog.at_level(logging.INFO, logger=_LOGGER):
        await server_thread.start()
    await server_thread.stop()
    # No "webui not serving" line: the start returned as the thread ended, before its timeout.
    assert caplog.messages == ["webui thread ended on an error"]
    assert "unable to open database file" in caplog.text
    assert (server_thread.is_alive(), _webui_threads()) == (False, [])
