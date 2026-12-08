"""``AmuleApiClient`` over loopback sockets: each transport failure is an unreachable daemon."""

import asyncio
import socket
import struct
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

import httpx
import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.domain.client_errors import ClientUnreachableError
from p2pwatch.domain.identifiers import ClientName
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.fake_amule_api import PASSWORD
from tests.support.adapters.driven.amule_api.entered_clients import EnterClient


class ConnectionHandler(Protocol):
    async def __call__(
        self, *, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None: ...


def _client(
    port: int, *, timeout_seconds: float = 5.0, request_bound_seconds: float = 10.0
) -> AmuleApiClient:
    fake_time, search_start_store = FakeTime(), FakeSearchStartStore()
    return AmuleApiClient(
        "127.0.0.1",
        client_name=ClientName("amuled"),
        port=port,
        password=PASSWORD,
        timeout_seconds=timeout_seconds,
        request_bound_seconds=request_bound_seconds,
        page_size=500,
        progress_poll_interval=timedelta(seconds=5),
        monotonic_clock=fake_time.monotonic,
        wall_clock=fake_time.wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
        transport_factory=httpx.AsyncHTTPTransport,
    )


@asynccontextmanager
async def _serving(handler: ConnectionHandler) -> AsyncIterator[int]:
    """A loopback server running ``handler`` on each connection; its port."""
    server = await asyncio.start_server(
        lambda reader, writer: handler(reader=reader, writer=writer), host="127.0.0.1", port=0
    )
    try:
        yield server.sockets[0].getsockname()[1]
    finally:
        server.close()
        await server.wait_closed()


async def _reset_after_the_request(
    *, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    await reader.readuntil(b"\r\n\r\n")
    # A zero linger makes the close send RST, as a crashed peer's kernel does.
    linger = struct.pack("ii", 1, 0)
    writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
    writer.transport.abort()


async def _close_after_the_request(
    *, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    await reader.readuntil(b"\r\n\r\n")
    writer.close()
    await writer.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "handler",
    [_reset_after_the_request, _close_after_the_request],
    ids=["reset", "closed without an answer"],
)
async def test_a_connection_lost_before_its_answer_is_an_unreachable_daemon(
    *, handler: ConnectionHandler, enter: EnterClient
) -> None:
    async with _serving(handler) as port:
        client = await enter(_client(port))

        with pytest.raises(ClientUnreachableError, match="POST /auth/login"):
            await client.status()


@dataclass(frozen=True, kw_only=True)
class _AnswerNothing:
    """Answers nothing, closing the connection once ``released`` is set."""

    released: asyncio.Event

    async def __call__(self, *, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await self.released.wait()
        writer.close()


@pytest.mark.asyncio
async def test_an_answer_past_the_timeout_is_an_unreachable_daemon(enter: EnterClient) -> None:
    released = asyncio.Event()

    async with _serving(_AnswerNothing(released=released)) as port:
        client = await enter(_client(port, timeout_seconds=0.1))
        try:
            with pytest.raises(ClientUnreachableError, match="POST /auth/login"):
                await client.status()
        finally:
            released.set()


@dataclass(frozen=True, kw_only=True)
class _Trickle:
    """Answers a 200 announcing a megabyte, then a byte every 0.05 s until ``released`` is set."""

    released: asyncio.Event

    async def __call__(self, *, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 1000000\r\n\r\n")
        with suppress(ConnectionError):  # the client hangs up once its bound expires
            while not self.released.is_set():
                writer.write(b" ")
                await writer.drain()
                await AsyncioMonotonicClock().sleep(timedelta(seconds=0.05))
        writer.close()


@pytest.mark.asyncio
async def test_an_answer_trickled_past_the_request_bound_is_an_unreachable_daemon(
    enter: EnterClient,
) -> None:
    """Each byte comes within the 1 s each read may take, so only the bound on the whole request,
    2 s, can end it."""
    released = asyncio.Event()

    async with _serving(_Trickle(released=released)) as port:
        # A byte every 0.05 s: a loaded machine stalling the loop up to 0.95 s never ends a read.
        client = await enter(_client(port, timeout_seconds=1.0, request_bound_seconds=2.0))
        status = asyncio.create_task(client.status())
        try:
            # Four times the bound, so a loaded machine's slowness never fails the test.
            finished, _ = await asyncio.wait({status}, timeout=8.0)

            assert finished == {status}, "the request outlived its 2 s bound"
            with pytest.raises(
                ClientUnreachableError, match="POST /auth/login: no whole answer within 2 s"
            ):
                status.result()
        finally:
            released.set()
            status.cancel()


@pytest.mark.asyncio
async def test_a_refused_connection_is_an_unreachable_daemon(enter: EnterClient) -> None:
    with socket.create_server(("127.0.0.1", 0)) as bound:
        port = bound.getsockname()[1]
    client = await enter(_client(port))

    with pytest.raises(ClientUnreachableError, match="POST /auth/login"):
        await client.status()
