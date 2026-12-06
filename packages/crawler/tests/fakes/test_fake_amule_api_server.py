"""``FakeAmuleApiServer``: the amuleapi fake served on a loopback socket."""

import asyncio
import threading
from datetime import timedelta

import httpx
import pytest
from starlette.types import Message

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.domain.identifiers import ClientName
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.fake_amule_api import PASSWORD, TOKEN, FakeAmuleApi
from tests.fakes.fake_amule_api_server import FakeAmuleApiServer


@pytest.mark.asyncio
async def test_the_real_client_logs_in_and_out_over_the_socket() -> None:
    api = FakeAmuleApi()

    with FakeAmuleApiServer(api) as server:
        search_start_store = FakeSearchStartStore()
        client = AmuleApiClient(
            server.host,
            client_name=ClientName("amuled"),
            port=server.port,
            password=PASSWORD,
            timeout_seconds=10.0,
            request_bound_seconds=60.0,
            page_size=500,
            progress_poll_interval=timedelta(seconds=5),
            transport_factory=httpx.AsyncHTTPTransport,
            monotonic_clock=api.monotonic_clock,
            wall_clock=FakeTime().wall,
            search_start_writer=search_start_store,
            search_start_reader=search_start_store,
        )
        async with client:
            pass

    assert (server.host, server.port != 0) == ("127.0.0.1", True)
    assert (api.logins, api.logouts) == (1, 1)


def test_a_request_the_fake_refuses_answers_500_and_fails_the_exit() -> None:
    api = FakeAmuleApi()
    server = FakeAmuleApiServer(api)

    with pytest.raises(KeyError, match="nope"), server:
        response = httpx.get(f"http://{server.host}:{server.port}/api/v1/nope")

    assert response.status_code == 500


@pytest.mark.asyncio
async def test_a_request_its_client_abandoned_before_its_body_is_dropped() -> None:
    api = FakeAmuleApi()
    received: asyncio.Queue[Message] = asyncio.Queue()
    received.put_nowait({"type": "http.disconnect"})
    sent: asyncio.Queue[Message] = asyncio.Queue()
    logout = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/logout",
        "query_string": b"",
        "headers": [(b"authorization", f"Bearer {TOKEN}".encode())],
    }

    with FakeAmuleApiServer(api) as server:
        await server._serve_http(logout, received.get, sent.put)

    assert (api.requests, server.failures, sent.qsize()) == ([], [], 0)


def test_wait_for_returns_once_a_request_makes_the_predicate_hold() -> None:
    api = FakeAmuleApi()

    with FakeAmuleApiServer(api) as server:
        login = threading.Thread(
            target=httpx.post,
            args=(f"http://{server.host}:{server.port}/api/v1/auth/login?include_token=true",),
            kwargs={"json": {"password": PASSWORD}},
        )
        login.start()
        assert server.wait_for(lambda seen: seen.logins == 1, timeout_seconds=5.0)
        login.join()


def test_wait_for_gives_up_after_its_timeout() -> None:
    with FakeAmuleApiServer(FakeAmuleApi()) as server:
        assert not server.wait_for(lambda seen: seen.logins == 1, timeout_seconds=0.01)
