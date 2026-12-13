"""The webui as the node serves it: on a thread built anew at its entry and at each relaunch, the
latest stopped first, and at its exit."""

import asyncio
import logging
import socket
import threading
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager, contextmanager

import httpx
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import AppScope
from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_webui_thread import (
    UvicornWebuiThread,
    serving_webui,
)
from tests.fakes.adapters.driven.fake_app_scope import FakeAppScope

_THREAD_LOGGER = "p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread"
_ENTER, _EXIT = ("enter", "webui"), ("exit", "webui")


async def _ok(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def _app_scope() -> FakeAppScope:
    return FakeAppScope(Starlette(routes=[Route("/", _ok)]))


def _serving_webui(
    app_scope: AppScope, *, address: tuple[str, int] = ("127.0.0.1", 0)
) -> AbstractAsyncContextManager[UvicornWebuiThread]:
    return serving_webui(
        app_scope, address=address, start_timeout_seconds=5.0, join_timeout_seconds=5.0
    )


def _held(holder: socket.socket) -> tuple[str, int]:
    """The address ``holder`` listens on, which no webui thread can bind while it does."""
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    host, port = holder.getsockname()
    return host, port


def _webui_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == "webui"]


def _webui_threads_joined() -> None:
    """Waits for the webui's threads to end, such as one whose bind failed."""
    for thread in _webui_threads():
        thread.join(timeout=5.0)


async def _served(address: tuple[str, int]) -> str:
    host, port = address
    async with httpx.AsyncClient() as http:
        return (await http.get(f"http://{host}:{port}/")).text


class _OpeningsHeldAfterTheFirst(AppScope):
    """Opens a bare app, holding each opening after the first, as a thread slow to bind, until
    ``released``; ``held`` is set once one waits."""

    def __init__(self) -> None:
        self._openings = 0
        self.held = threading.Event()
        self.released = threading.Event()

    @contextmanager
    def open_app(self) -> Iterator[Starlette]:
        self._openings += 1
        if self._openings > 1:
            self.held.set()
            self.released.wait(timeout=5.0)
        yield Starlette()


@pytest.mark.asyncio
async def test_it_serves_the_webui_on_a_thread_of_its_own() -> None:
    with socket.socket() as probe:  # once closed, nothing listens on its port
        probe.bind(("127.0.0.1", 0))
        address = probe.getsockname()

    async with _serving_webui(_app_scope(), address=address) as webui_thread:
        assert webui_thread.is_alive()
        assert await _served(address) == "ok"
        assert len(_webui_threads()) == 1


@pytest.mark.asyncio
async def test_no_webui_thread_is_left_after_its_exit() -> None:
    app_scope = _app_scope()

    async with _serving_webui(app_scope) as webui_thread:
        await webui_thread.relaunch()

    assert app_scope.threads == [_ENTER, _EXIT, _ENTER, _EXIT]
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_a_webui_whose_thread_ended_serves_again_once_relaunched() -> None:
    with socket.socket() as holder:
        address = _held(holder)
        async with _serving_webui(_app_scope(), address=address) as webui_thread:
            _webui_threads_joined()  # its bind failed: the port is held elsewhere
            ended = not webui_thread.is_alive()
            holder.close()

            await webui_thread.relaunch()

            assert (ended, webui_thread.is_alive()) == (True, True)
            assert await _served(address) == "ok"


@pytest.mark.asyncio
async def test_a_webui_relaunched_after_its_thread_ended_serves_in_a_scope_of_its_own() -> None:
    app_scope = _app_scope()
    with socket.socket() as holder:
        address = _held(holder)
        async with _serving_webui(app_scope, address=address) as webui_thread:
            holder.close()  # the first thread's bind failed: the port was held elsewhere

            await webui_thread.relaunch()

            assert app_scope.threads == [_ENTER, _EXIT, _ENTER]


@pytest.mark.asyncio
async def test_a_relaunch_stops_the_latest_thread_before_serving_on_one_built_anew() -> None:
    app_scope = _app_scope()

    async with _serving_webui(app_scope) as webui_thread:
        await webui_thread.relaunch()

        assert app_scope.threads == [_ENTER, _EXIT, _ENTER]
        assert (webui_thread.is_alive(), len(_webui_threads())) == (True, 1)


@pytest.mark.asyncio
async def test_a_webui_on_a_port_held_elsewhere_is_served_then_relaunched_without_raising(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with socket.socket() as holder:
        address = _held(holder)
        with caplog.at_level(logging.INFO, logger=_THREAD_LOGGER):
            async with _serving_webui(_app_scope(), address=address) as webui_thread:
                await webui_thread.relaunch()

    # Each bind failed, ending its thread, which the watch then finds ended.
    assert caplog.messages == ["webui thread ended on an error"] * 2
    assert _webui_threads() == []


async def _serve_then_stop(serving: AbstractAsyncContextManager[UvicornWebuiThread]) -> None:
    async with serving:
        pass


@pytest.mark.asyncio
async def test_a_start_cut_while_its_thread_binds_stops_that_thread() -> None:
    app_scope = _app_scope()
    serving = asyncio.create_task(_serve_then_stop(_serving_webui(app_scope)))
    await asyncio.sleep(0)  # noqa: TID251  # the thread starts, the start waits for its bind

    serving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await serving

    assert app_scope.threads == [_ENTER, _EXIT]
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_a_relaunch_cut_while_its_thread_binds_stops_that_thread() -> None:
    app_scope = _OpeningsHeldAfterTheFirst()
    async with _serving_webui(app_scope) as webui_thread:
        relaunching = asyncio.create_task(webui_thread.relaunch())
        # The latest stopped, the new thread binds.
        await asyncio.to_thread(app_scope.held.wait, 5.0)

        relaunching.cancel()
        app_scope.released.set()
        with pytest.raises(asyncio.CancelledError):
            await relaunching

        assert _webui_threads() == []
