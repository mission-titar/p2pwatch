"""``AmuleApiClient`` keeps the four client ports' promises over a loopback socket, an amuled
stopped and an amuleapi that no longer reaches it included."""

import asyncio
from collections.abc import Iterator
from contextlib import AsyncExitStack, ExitStack
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

import httpx
import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import ClientName
from tests.contracts.application.ports.driven.download_client_contract import (
    COMPLETED,
    RUNNING,
    STOPPED,
    DownloadClientContract,
)
from tests.contracts.application.ports.driven.search_client_contract import (
    REPORTED_FILENAME,
    SearchClientContract,
)
from tests.contracts.application.ports.driven.source_client_contract import (
    DOWNLOADED,
    SOURCE_NAME,
    SourceClientContract,
)
from tests.contracts.application.ports.driven.status_client_contract import (
    REPORTED_VERSION,
    StatusClientContract,
)
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.fake_amule_api import PASSWORD, FakeAmuleApi, error
from tests.fakes.fake_amule_api_server import FakeAmuleApiServer

type _Route = tuple[str, str]

_SEARCH: _Route = ("POST", "/api/v1/search")
_STATUS: _Route = ("GET", "/api/v1/status")
_START: _Route = ("POST", "/api/v1/downloads")
_DOWNLOADS: _Route = ("GET", "/api/v1/downloads")
_CANCEL: _Route = ("DELETE", f"/api/v1/downloads/{RUNNING.native_id}")
_RESUME: _Route = ("PATCH", f"/api/v1/downloads/{RUNNING.native_id}")
_SOURCES: _Route = ("GET", f"/api/v1/downloads/{DOWNLOADED.native_id}/clients")


class _Outage(StrEnum):
    STOPPED = "amuled stopped"
    WITHOUT_AMULED = "amuleapi without amuled"


def _client(server: FakeAmuleApiServer, *, api: FakeAmuleApi) -> AmuleApiClient:
    search_start_store = FakeSearchStartStore()
    return AmuleApiClient(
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


@dataclass(frozen=True, kw_only=True)
class _ServedClients:
    """Serves ``api`` on a socket kept in ``servers``, or one stopped at once, then enters its
    client on ``running_loop``, kept in ``clients``."""

    servers: ExitStack
    clients: AsyncExitStack
    running_loop: asyncio.AbstractEventLoop

    def __call__(self, api: FakeAmuleApi, /, *, stopped: bool = False) -> AmuleApiClient:
        server = FakeAmuleApiServer(api)
        if stopped:
            with server:
                pass
        else:
            self.servers.enter_context(server)
        entry = self.clients.enter_async_context(_client(server, api=api))
        return self.running_loop.run_until_complete(entry)


@pytest.fixture
def serve(running_loop: asyncio.AbstractEventLoop) -> Iterator[_ServedClients]:
    """Serves each api on a socket of its own, or one stopped at once, and enters its client on
    the loop, the contracts' fixtures being synchronous; at the end, each exits, then its server."""
    with ExitStack() as servers:
        clients = AsyncExitStack()
        yield _ServedClients(servers=servers, clients=clients, running_loop=running_loop)
        running_loop.run_until_complete(clients.aclose())


@pytest.fixture(params=list(_Outage), ids=str)
def outage(request: pytest.FixtureRequest) -> _Outage:
    return _Outage(request.param)


def _answering(response: httpx.Response, *routes: _Route) -> FakeAmuleApi:
    api = FakeAmuleApi()
    for route in routes:
        api.overrides[route] = lambda _: response
    return api


def _refusing(*routes: _Route) -> FakeAmuleApi:
    return _answering(error(500, code="amuled_rejected", message="refused"), *routes)


def _unreachable(
    outage: _Outage, *, serve: _ServedClients, routes: tuple[_Route, ...]
) -> AmuleApiClient:
    """A client of a server stopped before its first call, or of an amuleapi that answers its
    login, then ``routes`` 503, amuled out of its reach."""
    if outage is _Outage.WITHOUT_AMULED:
        return serve(_answering(error(503, code="ec_unavailable"), *routes))
    return serve(FakeAmuleApi(), stopped=True)


class TestAmuleApiClient(
    SearchClientContract, StatusClientContract, DownloadClientContract, SourceClientContract
):
    @pytest.fixture
    def search_client(self, serve: _ServedClients) -> AmuleApiClient:
        result = {"hash": "8f" * 16, "name": REPORTED_FILENAME, "size_bytes": 10, "sources": {}}
        return serve(FakeAmuleApi(results=[result]))

    @pytest.fixture
    def search_clock(self) -> MonotonicClock:
        return FakeTime().monotonic

    @pytest.fixture
    def endless_search_client(
        self, *, serve: _ServedClients, search_clock: MonotonicClock
    ) -> AmuleApiClient:
        return serve(FakeAmuleApi(progress={"state": "running"}, monotonic_clock=search_clock))

    @pytest.fixture
    def unreachable_search_client(
        self, *, serve: _ServedClients, outage: _Outage
    ) -> AmuleApiClient:
        return _unreachable(outage, serve=serve, routes=(_SEARCH,))

    @pytest.fixture
    def refusing_search_client(self, serve: _ServedClients) -> AmuleApiClient:
        return serve(_refusing(_SEARCH))

    @pytest.fixture
    def status_client(self, serve: _ServedClients) -> AmuleApiClient:
        return serve(FakeAmuleApi(version={"daemon_version": REPORTED_VERSION}))

    @pytest.fixture
    def unreachable_status_client(
        self, *, serve: _ServedClients, outage: _Outage
    ) -> AmuleApiClient:
        return _unreachable(outage, serve=serve, routes=(_STATUS,))

    @pytest.fixture
    def refusing_status_client(self, serve: _ServedClients) -> AmuleApiClient:
        return serve(_refusing(_STATUS))

    @pytest.fixture
    def credentials_refusing_status_client(self, serve: _ServedClients) -> AmuleApiClient:
        return serve(FakeAmuleApi(password=f"not {PASSWORD}"))

    @pytest.fixture
    def download_client(self, serve: _ServedClients) -> AmuleApiClient:
        self._download_api = FakeAmuleApi(
            downloads=[{"hash": RUNNING.native_id, "status": "downloading", "size_bytes": 10}],
            shared=[{"hash": COMPLETED.native_id, "size_bytes": 10}],
        )
        return serve(self._download_api)

    @pytest.fixture
    def stopped_download_client(self, serve: _ServedClients) -> AmuleApiClient:
        row = {"hash": STOPPED.native_id, "status": "stopped", "size_bytes": 10}
        return serve(FakeAmuleApi(downloads=[row]))

    @pytest.fixture
    def unreachable_download_client(
        self, *, serve: _ServedClients, outage: _Outage
    ) -> AmuleApiClient:
        return _unreachable(outage, serve=serve, routes=(_START, _DOWNLOADS, _CANCEL, _RESUME))

    @pytest.fixture
    def refusing_download_client(self, serve: _ServedClients) -> AmuleApiClient:
        return serve(_refusing(_START, _DOWNLOADS, _CANCEL, _RESUME))

    def queued(self) -> list[FileKey]:
        """The hash of each ed2k link amuleapi was given, ``ed2k://|file|<name>|<size>|<hash>|/``."""
        return [
            FileKey(network=Network.ED2K, native_id=link.split("|")[4])
            for link in self._download_api.added_links
        ]

    @pytest.fixture
    def source_client(self, serve: _ServedClients) -> AmuleApiClient:
        row = {"ecid": 1, "name": SOURCE_NAME, "role": "downloading_from"}
        return serve(FakeAmuleApi(clients={DOWNLOADED.native_id: [row]}))

    @pytest.fixture
    def unreachable_source_client(
        self, *, serve: _ServedClients, outage: _Outage
    ) -> AmuleApiClient:
        return _unreachable(outage, serve=serve, routes=(_SOURCES,))

    @pytest.fixture
    def refusing_source_client(self, serve: _ServedClients) -> AmuleApiClient:
        return serve(_refusing(_SOURCES))
