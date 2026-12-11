"""The webui as the node serves it: on a thread built anew at its start and at each relaunch, the
latest stopped first, and at the exit."""

import asyncio
import logging
import socket
import threading
from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread import UvicornServerThread
from p2pwatch.composition.served_webui import serve_webui
from tests.fakes.adapters.driven.fake_app_scope import FakeAppScope

_THREAD_LOGGER = "p2pwatch.adapters.driven.uvicorn_webui.uvicorn_server_thread"


async def _ok(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


class _Threads:
    """Builds the webui's threads on ``address``, keeping each, as the composition builds them;
    ``building`` is set at each build."""

    def __init__(self, address: tuple[str, int] = ("127.0.0.1", 0)) -> None:
        self.address = address
        self.app_scope = FakeAppScope(Starlette(routes=[Route("/", _ok)]))
        self.built: list[UvicornServerThread] = []
        self.building = asyncio.Event()

    def build(self) -> UvicornServerThread:
        self.building.set()
        self.built.append(
            UvicornServerThread(
                self.app_scope,
                address=self.address,
                start_timeout_seconds=5.0,
                join_timeout_seconds=5.0,
            )
        )
        return self.built[-1]


@pytest_asyncio.fixture
async def threads() -> AsyncIterator[_Threads]:
    """The webui's threads a test builds, each stopped at its end."""
    threads = _Threads()
    yield threads
    for thread in threads.built:
        await thread.stop()


def _webui_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name == "webui"]


async def _served(thread: UvicornServerThread) -> str:
    host, port = thread.bound_address
    async with httpx.AsyncClient() as http:
        return (await http.get(f"http://{host}:{port}/")).text


@pytest.mark.asyncio
async def test_it_serves_the_webui_on_a_thread_of_its_own(threads: _Threads) -> None:
    async with serve_webui(threads.build) as webui:
        assert webui.is_alive()
        assert await _served(threads.built[0]) == "ok"
        assert len(_webui_threads()) == 1


@pytest.mark.asyncio
async def test_no_webui_thread_is_left_after_its_exit(threads: _Threads) -> None:
    async with serve_webui(threads.build) as webui:
        await webui.relaunch()

    assert len(threads.built) == 2
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_a_webui_whose_thread_ended_serves_again_once_relaunched(threads: _Threads) -> None:
    async with serve_webui(threads.build) as webui:
        await threads.built[0].stop()
        ended = not webui.is_alive()

        await webui.relaunch()

        assert (ended, webui.is_alive()) == (True, True)
        assert await _served(threads.built[1]) == "ok"


@pytest.mark.asyncio
async def test_a_webui_relaunched_after_its_thread_ended_serves_in_a_scope_of_its_own(
    threads: _Threads,
) -> None:
    async with serve_webui(threads.build) as webui:
        await threads.built[0].stop()

        await webui.relaunch()

        assert threads.app_scope.threads == [
            ("enter", "webui"),
            ("exit", "webui"),
            ("enter", "webui"),
        ]


@pytest.mark.asyncio
async def test_a_relaunch_stops_the_latest_thread_before_serving_on_one_built_anew(
    threads: _Threads,
) -> None:
    async with serve_webui(threads.build) as webui:
        await webui.relaunch()

        assert [thread.is_alive() for thread in threads.built] == [False, True]
        assert len(_webui_threads()) == 1


@pytest.mark.asyncio
async def test_a_webui_on_a_port_held_elsewhere_is_served_then_relaunched_without_raising(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        threads = _Threads(holder.getsockname())
        with caplog.at_level(logging.INFO, logger=_THREAD_LOGGER):
            async with serve_webui(threads.build) as webui:
                await webui.relaunch()

    # Each bind failed, ending its thread, which the watch then finds ended.
    assert caplog.messages == ["webui thread ended on an error"] * 2
    assert _webui_threads() == []


async def _serve_then_stop(threads: _Threads) -> None:
    async with serve_webui(threads.build):
        pass


@pytest.mark.asyncio
async def test_a_start_cut_while_its_thread_binds_stops_that_thread(threads: _Threads) -> None:
    serving = asyncio.create_task(_serve_then_stop(threads))
    await asyncio.sleep(0)  # noqa: TID251  # the thread starts, the start waits for its bind

    serving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await serving

    assert len(threads.built) == 1
    assert _webui_threads() == []


@pytest.mark.asyncio
async def test_a_relaunch_cut_while_its_thread_binds_stops_that_thread(threads: _Threads) -> None:
    async with serve_webui(threads.build) as webui:
        threads.building.clear()
        relaunching = asyncio.create_task(webui.relaunch())
        await threads.building.wait()  # the latest stopped, the new thread starts and binds

        relaunching.cancel()
        with pytest.raises(asyncio.CancelledError):
            await relaunching

        assert len(threads.built) == 2
        assert _webui_threads() == []
