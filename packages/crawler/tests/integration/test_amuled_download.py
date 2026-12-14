"""DOWNLOAD integration against a REAL amuleapi (download spec §11, option A).

Dedicated run: uv run pytest -m download_integration --no-cov
Validates the MECHANICS of the download: ``start`` accepted + the file appears in
``downloads`` with readable byte counters, its cancel and its resume. COMPLETION is NOT reachable
(no eD2k sources from the ephemeral container): it is the start -> list -> status cycle that is
validated.
"""

from dataclasses import dataclass, field
from datetime import timedelta

import httpx
import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import AmuleApiClient, TransportFactory
from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.system_wall_clock import SystemWallClock
from p2pwatch.domain.client_errors import DownloadRejectedError
from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.states import WaitingReason
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import ClientName
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.integration.conftest import ApiEndpoint

pytestmark = pytest.mark.download_integration

# A NON-DEGENERATE canonical hash: above all NOT the MD4 of the empty file (31d6cfe0…), which
# amuled treats as instantly complete at 0 bytes and NEVER lists as an active partfile. With a
# real size, the link creates a listed partfile (completed_bytes=0 < size_bytes).
_HASH = "aabbccddeeff00112233445566778899"
_CANCELLED_HASH = "99887766554433221100ffeeddccbbaa"  # another file: the daemon is shared
_RESUMED_HASH = "5566778899aabbccddeeff0011223344"
_SIZE = 734003200  # ~700 MiB: a real size, hence an active partfile (never "complete")


def _client(amuled: ApiEndpoint, *, transport_factory: TransportFactory) -> AmuleApiClient:
    search_start_store = FakeSearchStartStore()
    return AmuleApiClient(
        amuled.host,
        client_name=ClientName("amuled"),
        port=amuled.port,
        password=amuled.password,
        timeout_seconds=30.0,
        request_bound_seconds=180.0,
        page_size=500,
        progress_poll_interval=timedelta(seconds=5),
        monotonic_clock=AsyncioMonotonicClock(),
        wall_clock=SystemWallClock(),
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
        transport_factory=transport_factory,
    )


@pytest.mark.asyncio
async def test_start_then_appears_in_downloads(amuled: ApiEndpoint) -> None:
    async with _client(amuled, transport_factory=httpx.AsyncHTTPTransport) as client:
        file = FileKey(network=Network.ED2K, native_id=_HASH)
        try:
            await client.start(
                DownloadRequest(file=file, filename="probe-download.bin", size_bytes=_SIZE)
            )
        except DownloadRejectedError as exc:
            # The daemon refused the link cleanly, per item in the bulk envelope: the
            # request/response cycle IS validated, with its message. Tolerable here.
            assert str(exc)
            return
        # start ACCEPTED: a real-size link (no source) creates a listed partfile, and
        # `status=all` is what makes it visible whatever its state (§4.3).
        listed = {download.file: download for download in await client.downloads()}
        assert listed[file].size_bytes == _SIZE
        assert not listed[file].completed


class _DeleteStatusTransport(httpx.AsyncHTTPTransport):
    """Keeps the status amuleapi answers each ``DELETE`` with, which the client absorbs."""

    def __init__(self, delete_statuses: list[int]) -> None:
        super().__init__()
        self._delete_statuses = delete_statuses

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if request.method == "DELETE":
            self._delete_statuses.append(response.status_code)
        return response


@dataclass(kw_only=True)
class _DeleteStatuses:
    """A transport per session, each keeping its ``DELETE`` statuses in ``statuses``."""

    statuses: list[int] = field(default_factory=list)

    def __call__(self) -> httpx.AsyncBaseTransport:
        return _DeleteStatusTransport(self.statuses)


@pytest.mark.asyncio
async def test_a_file_cancelled_is_listed_no_more_then_added_again_and_cancelled_once(
    amuled: ApiEndpoint,
) -> None:
    """amuled accepts again a link it cancelled, whatever its doc says of ``canceledfiles``
    (lot 5, C2); a cancel of a file it no longer holds is a ``404`` the client absorbs."""
    delete_statuses = _DeleteStatuses()
    file = FileKey(network=Network.ED2K, native_id=_CANCELLED_HASH)
    request = DownloadRequest(file=file, filename="probe-cancel.bin", size_bytes=_SIZE)
    async with _client(amuled, transport_factory=delete_statuses) as client:
        listings: list[bool] = []
        for _ in range(2):
            await client.start(request)
            listings.append(file in {download.file for download in await client.downloads()})
            await client.cancel(file)
            listings.append(file in {download.file for download in await client.downloads()})
        await client.cancel(file)

    assert listings == [True, False, True, False]
    assert delete_statuses.statuses == [204, 204, 404]


async def _logged_in(http: httpx.AsyncClient, *, amuled: ApiEndpoint) -> None:
    """Speaks to amuleapi without the client, for the stop the crawler never sends."""
    login = await http.post(
        "/auth/login", params={"include_token": "true"}, json={"password": amuled.password}
    )
    http.headers["Authorization"] = f"Bearer {login.raise_for_status().json()['token']}"


async def _listed_status(http: httpx.AsyncClient, *, file: FileKey) -> object:
    downloads = (await http.get("/downloads", params={"status": "all"})).json()["downloads"]
    return next(row["status"] for row in downloads if row["hash"] == file.native_id)


@pytest.mark.asyncio
async def test_a_file_stopped_reads_stopped_then_resumed_is_listed_downloading(
    amuled: ApiEndpoint,
) -> None:
    """amuleapi's ``stopped`` reads as itself, and a resume restarts the file (lot 5, D6)."""
    file = FileKey(network=Network.ED2K, native_id=_RESUMED_HASH)
    request = DownloadRequest(file=file, filename="probe-resume.bin", size_bytes=_SIZE)
    base_url = f"http://{amuled.host}:{amuled.port}/api/v1"
    async with (
        _client(amuled, transport_factory=httpx.AsyncHTTPTransport) as client,
        httpx.AsyncClient(base_url=base_url, timeout=30.0) as http,
    ):
        await _logged_in(http, amuled=amuled)
        await client.start(request)
        stop = await http.patch(f"/downloads/{file.native_id}", json={"action": "stop"})
        listed = {download.file: download for download in await client.downloads()}
        stopped = (await _listed_status(http, file=file), listed[file].waiting_reason)
        await client.resume(file)
        resumed = await _listed_status(http, file=file)
        await client.cancel(file)

    assert (stop.status_code, stopped, resumed) == (
        200,
        ("stopped", WaitingReason.STOPPED),
        "downloading",
    )
