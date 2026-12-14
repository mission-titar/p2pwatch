"""``AmuleApiClient``: auth, search, status, downloads (spec amuleapi §4)."""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import cast

import httpx
import pytest

from p2pwatch.adapters.driven.amule_api.amule_api_client import REQUESTS_PER_CALL, AmuleApiClient
from p2pwatch.adapters.driven.amule_api.errors import ApiAuthError, ApiUnreachableError
from p2pwatch.application.ports.driven.download_client import DownloadClient
from p2pwatch.application.ports.driven.source_client import SourceClient
from p2pwatch.domain.client_errors import (
    ClientUnreachableError,
    DownloadRejectedError,
    ReadRejectedError,
    SearchFailedError,
)
from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.status import DownloadStatus
from p2pwatch.domain.expected_error import ExpectedError
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.source import SourceRole, SourceServer
from p2pwatch.domain.status_reading import ChannelStatus
from tests.fakes.adapters.driven.fake_search_start_store import FakeSearchStartStore
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.fake_amule_api import PASSWORD, TOKEN, FakeAmuleApi, error
from tests.support.adapters.driven.amule_api.entered_clients import EnterClient

_HASH = "8b54a3c20fae9e4b9f7e0c2c8c01b6b1"
_KEY = FileKey(network=Network.ED2K, native_id=_HASH)


_PAGE_SIZE = 500
_PROGRESS_POLL_INTERVAL = timedelta(seconds=5)


def _client(
    api: FakeAmuleApi,
    *,
    password: str = PASSWORD,
    page_size: int = _PAGE_SIZE,
    progress_poll_interval: timedelta = _PROGRESS_POLL_INTERVAL,
) -> AmuleApiClient:
    search_start_store = FakeSearchStartStore()
    return AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=password,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=page_size,
        progress_poll_interval=progress_poll_interval,
        transport_factory=api.transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )


def _paths(api: FakeAmuleApi, *, path: str) -> list[httpx.URL]:
    """Every request made to one route, in order (the exit adds a logout after the assertions)."""
    return [request.url for request in api.requests if request.url.path == path]


def _seconds_after_start(api: FakeAmuleApi, *, method: str, path: str) -> list[float]:
    """When each call to one route was made, in seconds after the search's network start."""
    assert api.search_started_at is not None
    start: MonotonicInstant = api.search_started_at
    return [
        (moment - start).total_seconds()
        for moment, request in api.calls
        if request.method == method and request.url.path == path
    ]


def _progress_polls(api: FakeAmuleApi) -> list[float]:
    """The reads asking for no row: the polls of the progress envelope."""
    assert api.search_started_at is not None
    return [
        (moment - api.search_started_at).total_seconds()
        for moment, request in api.calls
        if request.url.path == "/api/v1/search/42/results"
        and request.url.params.get("limit") == "0"
    ]


def _result(name: str = "Keroro.095.avi") -> dict[str, object]:
    return {"hash": _HASH, "name": name, "size_bytes": 10, "sources": {"total": 1}}


@pytest.mark.asyncio
async def test_the_login_asks_for_a_token_and_arms_the_bearer(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))
    await client.status()

    login = api.requests[0]
    assert login.url.path == "/api/v1/auth/login"
    # The token has to be asked for: the default reply carries only the cookie (spec §6).
    assert login.url.params.get("include_token") == "true"
    assert api.requests[1].headers["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.asyncio
async def test_calls_share_one_login(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))
    await client.status()
    await client.status()

    assert api.logins == 1


@dataclass(frozen=True, kw_only=True)
class _YieldingRoundTrip:
    """Suspends like a real request, letting the other callers in, then ``api`` answers."""

    api: FakeAmuleApi

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)  # noqa: TID251
        return self.api.handle(request)


def _yielding_client(api: FakeAmuleApi) -> AmuleApiClient:
    """A client whose every request suspends like a real one, letting the other callers in."""
    transport = httpx.MockTransport(_YieldingRoundTrip(api=api))
    search_start_store = FakeSearchStartStore()
    return AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=_PAGE_SIZE,
        progress_poll_interval=_PROGRESS_POLL_INTERVAL,
        transport_factory=lambda: transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )


@pytest.mark.asyncio
async def test_concurrent_first_calls_log_in_once(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: error(503, code="login_disabled")
    client = await enter(_yielding_client(api))  # amuled not ready: no session yet
    del api.overrides[("POST", "/api/v1/auth/login")]
    await asyncio.gather(*(client.status() for _ in range(5)))

    assert api.logins == 1  # one session: no AsyncClient opened for nothing


@pytest.mark.asyncio
async def test_an_empty_password_is_refused_without_asking(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api, password=""))

    with pytest.raises(ApiAuthError):
        await client.status()
    assert api.requests == []


@pytest.mark.asyncio
async def test_a_wrong_password_is_a_config_error_not_a_loop_case(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api, password="wrong"))

    with pytest.raises(ApiAuthError):
        await client.status()


@pytest.mark.asyncio
async def test_a_login_reply_without_a_token_is_a_config_error(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: httpx.Response(
        200, json={"role": "admin"}
    )
    client = await enter(_client(api))

    with pytest.raises(ApiAuthError):
        await client.status()


@pytest.mark.asyncio
async def test_login_disabled_is_a_daemon_that_is_not_ready(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: error(
        503, code="login_disabled", message="no password configured"
    )
    client = await enter(_client(api))

    with pytest.raises(ApiUnreachableError):
        await client.status()


def _refuse(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


@pytest.mark.asyncio
async def test_a_dead_transport_is_an_unreachable_daemon(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = _refuse
    client = await enter(_client(api))

    with pytest.raises(ApiUnreachableError):
        await client.status()


@pytest.mark.asyncio
async def test_the_exit_logs_out_once_and_tolerates_a_failure() -> None:
    api = FakeAmuleApi()
    client = _client(api)
    async with client:
        api.overrides[("POST", "/api/v1/auth/logout")] = lambda _: error(401, code="unauthorized")
    async with client:  # entered again: its second exit sends nothing
        pass

    assert [request.url.path for request in api.requests].count("/api/v1/auth/logout") == 1


@pytest.mark.asyncio
async def test_a_call_after_the_exit_raises_instead_of_logging_in_again() -> None:
    api = FakeAmuleApi()
    async with _client(api) as client:
        pass

    with pytest.raises(ApiUnreachableError, match="closed"):
        await client.status()
    assert api.logins == 1  # nothing would revoke a session opened past the shutdown


@dataclass(kw_only=True)
class _SecondLoginHeld:
    """Refuses the first login, then holds the next one until ``login_released`` is set."""

    api: FakeAmuleApi
    login_reached: asyncio.Event
    login_released: asyncio.Event
    logins_asked: int = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/login":
            self.logins_asked += 1
            if self.logins_asked == 1:  # the entry's, amuled down
                raise httpx.ConnectError("connection refused", request=request)
            self.login_reached.set()
            await self.login_released.wait()
        return self.api.handle(request)


@pytest.mark.asyncio
async def test_an_exit_during_a_login_revokes_the_session_it_opened() -> None:
    api = FakeAmuleApi()
    login_reached, login_released = asyncio.Event(), asyncio.Event()
    transport = httpx.MockTransport(
        _SecondLoginHeld(api=api, login_reached=login_reached, login_released=login_released)
    )
    search_start_store = FakeSearchStartStore()
    client = AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=_PAGE_SIZE,
        progress_poll_interval=_PROGRESS_POLL_INTERVAL,
        transport_factory=lambda: transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )
    async with client:
        call = asyncio.create_task(client.status())
        await login_reached.wait()
        asyncio.get_running_loop().call_soon(login_released.set)  # once the exit waits for it
    outcomes = await asyncio.gather(call, return_exceptions=True)

    assert (api.logins, api.logouts) == (1, 1), outcomes


@dataclass(frozen=True, kw_only=True)
class _StatusRefusedDuringTheLogout:
    """Answers the status a 401 once the logout is reached, holding the logout until released."""

    api: FakeAmuleApi
    status_reached: asyncio.Event
    logout_reached: asyncio.Event
    logout_released: asyncio.Event

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/status":
            self.status_reached.set()
            await self.logout_reached.wait()  # the client closed, its session not yet dropped
            return error(401, code="unauthorized")
        if request.url.path == "/api/v1/auth/logout":
            self.logout_reached.set()
            await self.logout_released.wait()
        return self.api.handle(request)


@pytest.mark.asyncio
async def test_a_401_answered_during_the_exit_logs_in_no_more() -> None:
    api = FakeAmuleApi()
    status_reached = asyncio.Event()
    logout_reached, logout_released = asyncio.Event(), asyncio.Event()
    transport = httpx.MockTransport(
        _StatusRefusedDuringTheLogout(
            api=api,
            status_reached=status_reached,
            logout_reached=logout_reached,
            logout_released=logout_released,
        )
    )
    search_start_store = FakeSearchStartStore()
    client = AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=_PAGE_SIZE,
        progress_poll_interval=_PROGRESS_POLL_INTERVAL,
        transport_factory=lambda: transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )
    async with client:
        call = asyncio.create_task(client.status())
        await status_reached.wait()
        call.add_done_callback(lambda _: logout_released.set())

    with pytest.raises(ApiUnreachableError, match="closed"):
        await call
    assert api.logins == 1  # a token minted now would never be revoked


@pytest.mark.asyncio
async def test_the_entry_logs_in(enter: EnterClient) -> None:
    api = FakeAmuleApi()

    await enter(_client(api))

    assert api.logins == 1


@pytest.mark.asyncio
async def test_a_call_on_a_client_never_entered_is_a_bug_asking_nothing() -> None:
    api = FakeAmuleApi()

    with pytest.raises(RuntimeError, match="never entered") as raised:
        await _client(api).status()

    assert not isinstance(raised.value, ExpectedError)  # the supervisor counts it as a bug
    assert api.requests == []


@pytest.mark.asyncio
async def test_a_call_after_a_tolerated_unreachable_entry_logs_in_and_succeeds(
    *, caplog: pytest.LogCaptureFixture, enter: EnterClient
) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = _refuse
    client = _client(api)

    with caplog.at_level(
        logging.WARNING, logger="p2pwatch.adapters.driven.amule_api.amule_api_client"
    ):
        await enter(client)

    assert [record.getMessage() for record in caplog.records] == [
        "amuled unreachable at startup (POST /auth/login: connection refused): tolerated, "
        "the jobs retry"
    ]
    del api.overrides[("POST", "/api/v1/auth/login")]
    await client.status()  # the session opens once the daemon listens
    assert api.logins == 1


@dataclass(frozen=True, kw_only=True)
class _RecordingTransportFactory:
    """``api``'s transport, each one built kept in ``transports``."""

    api: FakeAmuleApi
    transports: list[httpx.MockTransport]

    def __call__(self) -> httpx.MockTransport:
        self.transports.append(self.api.transport())
        return self.transports[-1]


@pytest.mark.asyncio
async def test_a_session_opened_after_a_failed_login_gets_a_transport_of_its_own(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = _refuse
    transports: list[httpx.MockTransport] = []
    search_start_store = FakeSearchStartStore()
    client = AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=_PAGE_SIZE,
        progress_poll_interval=_PROGRESS_POLL_INTERVAL,
        transport_factory=_RecordingTransportFactory(api=api, transports=transports),
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )
    await enter(client)
    del api.overrides[("POST", "/api/v1/auth/login")]
    await client.status()

    # The failed login closed its session, and the transport with it.
    assert len(transports) == 2


class _ClosingTransport(httpx.MockTransport):
    """A mock transport that keeps whether its client closed it."""

    closed = False

    async def aclose(self) -> None:
        self.closed = True


@dataclass(frozen=True, kw_only=True)
class _NeverAnswered:
    """Sets ``reached`` at the first request, then answers none."""

    api: FakeAmuleApi
    reached: asyncio.Event

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.reached.set()
        await asyncio.Event().wait()  # never answered
        return self.api.handle(request)


@pytest.mark.asyncio
async def test_a_login_cancelled_in_flight_closes_its_session(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    login_reached = asyncio.Event()
    transport = _ClosingTransport(_NeverAnswered(api=api, reached=login_reached))
    search_start_store = FakeSearchStartStore()
    client = AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=_PAGE_SIZE,
        progress_poll_interval=_PROGRESS_POLL_INTERVAL,
        transport_factory=lambda: transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )
    entry = asyncio.create_task(enter(client))
    await login_reached.wait()

    entry.cancel()

    with pytest.raises(asyncio.CancelledError):
        await entry
    assert transport.closed


@dataclass(frozen=True, kw_only=True)
class _LoginNeverAnswered:
    """Keeps each login in ``logins`` and answers none; ``api`` answers the other requests."""

    api: FakeAmuleApi
    logins: list[httpx.Request]

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/login":
            self.logins.append(request)
            await asyncio.Event().wait()  # never answered
        return self.api.handle(request)


@pytest.mark.asyncio
async def test_a_call_queued_behind_a_login_cut_in_flight_fails_with_it(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi()
    logins: list[httpx.Request] = []
    transport = httpx.MockTransport(_LoginNeverAnswered(api=api, logins=logins))
    search_start_store = FakeSearchStartStore()
    client = AmuleApiClient(
        "amuled.test",
        client_name=ClientName("amuled"),
        port=4711,
        password=PASSWORD,
        timeout_seconds=10.0,
        request_bound_seconds=60.0,
        page_size=_PAGE_SIZE,
        progress_poll_interval=_PROGRESS_POLL_INTERVAL,
        transport_factory=lambda: transport,
        monotonic_clock=api.monotonic_clock,
        wall_clock=FakeTime().wall,
        search_start_writer=search_start_store,
        search_start_reader=search_start_store,
    )
    cut = asyncio.create_task(enter(client))
    queued = asyncio.create_task(client.status())
    # The entry's login in flight, the call queued behind it, then the entry cut.
    await asyncio.sleep(0)  # noqa: TID251
    cut.cancel()

    with pytest.raises(ApiUnreachableError, match="the login this call waited for failed"):
        await queued
    assert len(logins) == 1


@dataclass(kw_only=True)
class _StaleOnce:
    """Refuses the first status read as a stale token, then answers ``api``'s status."""

    api: FakeAmuleApi
    count: int = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        if self.count == 1:
            return error(401, code="unauthorized", message="credentials changed")
        return httpx.Response(200, json=self.api.status)


@pytest.mark.asyncio
async def test_a_stale_token_is_renewed_once(enter: EnterClient) -> None:
    """§7.3: a 401 is terminal for the session, so we re-login once and never loop."""
    api = FakeAmuleApi()
    client = await enter(_client(api))
    stale = _StaleOnce(api=api)
    api.overrides[("GET", "/api/v1/status")] = stale
    await client.status()

    assert api.logins == 2
    assert stale.count == 2


@pytest.mark.asyncio
async def test_a_second_401_ends_the_session_instead_of_looping(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))
    api.overrides[("GET", "/api/v1/status")] = lambda _: error(401, code="unauthorized")

    with pytest.raises(ApiUnreachableError):
        await client.status()
    # One re-login, one retry, then it stops: the limiter locks an IP out after 30 rejects.
    assert api.logins == 2
    assert [request.url.path for request in api.requests].count("/api/v1/status") == 2


@dataclass(kw_only=True)
class _StaleTwice:
    """Refuses the first two status reads as stale tokens, then answers ``api``'s status."""

    api: FakeAmuleApi
    count: int = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        if self.count <= 2:
            return error(401, code="unauthorized", message="amuleapi restarted")
        return httpx.Response(200, json=self.api.status)


@pytest.mark.asyncio
async def test_calls_rejected_together_renew_the_token_once(enter: EnterClient) -> None:
    """A daemon restart rejects every call in flight: one login renews them all."""
    api = FakeAmuleApi()
    client = await enter(_yielding_client(api))
    api.overrides[("GET", "/api/v1/status")] = _StaleTwice(api=api)
    await asyncio.gather(client.status(), client.status())

    assert api.logins == 2  # the first session's, then one renewal for both calls


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("login_answer", "failure"),
    [
        (error(503, code="login_disabled"), ApiUnreachableError),
        (error(401, code="invalid_credentials"), ApiAuthError),
    ],
    ids=["unreachable", "password refused"],
)
async def test_first_calls_queued_behind_a_failed_login_fail_with_it(
    *, login_answer: httpx.Response, failure: type[Exception], enter: EnterClient
) -> None:
    """Each trying its own would wait one more request bound per call ahead of it."""
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: error(503, code="login_disabled")
    client = await enter(_yielding_client(api))  # amuled not ready: no session yet
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: login_answer

    outcomes = await asyncio.gather(*(client.status() for _ in range(8)), return_exceptions=True)

    assert [type(outcome) for outcome in outcomes] == [failure] * 8
    assert len(_paths(api, path="/api/v1/auth/login")) == 2  # the entry's, then one for all


@pytest.mark.asyncio
async def test_calls_queued_behind_a_failed_renewal_fail_with_it(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_yielding_client(api))
    api.overrides[("GET", "/api/v1/status")] = lambda _: error(401, code="unauthorized")
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: error(503, code="login_disabled")

    outcomes = await asyncio.gather(*(client.status() for _ in range(8)), return_exceptions=True)

    assert [type(outcome) for outcome in outcomes] == [ApiUnreachableError] * 8
    assert len(_paths(api, path="/api/v1/auth/login")) == 2  # the session's, then one renewal


@pytest.mark.asyncio
async def test_a_call_at_its_worst_takes_the_requests_the_client_declares(
    enter: EnterClient,
) -> None:
    # Its login, its request refused with 401, the login again and the request resent; a login
    # it waits behind takes the place of its own (the tests above).
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _: error(503, code="login_disabled")
    client = await enter(_client(api))  # amuled not ready: no session yet
    del api.overrides[("POST", "/api/v1/auth/login")]
    api.overrides[("GET", "/api/v1/status")] = lambda _: error(401, code="unauthorized")

    with pytest.raises(ApiUnreachableError):
        await client.status()

    assert len(api.requests) - 1 == REQUESTS_PER_CALL  # past the entry's login


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [b"<html>", b"[" * 100_000 + b"]" * 100_000, b'{"a":' * 100_000 + b"1" + b"}" * 100_000],
    ids=["not json", "arrays nested past the recursion limit", "objects nested past it"],
)
async def test_a_body_that_is_not_json_is_an_unreachable_daemon(
    *, body: bytes, enter: EnterClient
) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))
    api.overrides[("GET", "/api/v1/status")] = lambda _: httpx.Response(200, content=body)

    with pytest.raises(ApiUnreachableError):
        await client.status()


# --- search(): one call per search ---------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(("channel", "search_type"), [("ed2k", "global"), ("kad", "kad")])
async def test_search_starts_the_keyword_on_the_channels_search_type(
    *, channel: Channel, search_type: str, enter: EnterClient
) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))

    await client.search(Keyword("keroro"), channel=channel, budget_seconds=120)

    start = api.requests[1]
    assert start.url.path == "/api/v1/search"
    assert json.loads(start.content) == {"query": "keroro", "type": search_type}


def test_the_client_declares_the_channels_it_searches() -> None:
    assert _client(FakeAmuleApi()).channels() == ("ed2k", "kad")


def test_the_client_tells_the_bound_of_its_requests_it_was_given() -> None:
    assert _client(FakeAmuleApi()).request_bound == timedelta(seconds=60)


@pytest.mark.asyncio
async def test_search_answers_the_results_with_their_keyword_and_counts_what_it_drops(
    enter: EnterClient,
) -> None:
    rows = [_result(f"Keroro.{index:04d}.avi") | {"hash": f"{index:032x}"} for index in range(501)]
    api = FakeAmuleApi(results=[*rows, {"hash": "nope"}])
    client = await enter(_client(api))

    answer = await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=120)

    assert len(answer.reported_files) == 501
    assert {reported_file.keyword for reported_file in answer.reported_files} == {"keroro"}
    assert answer.skipped_result_count == 1


@pytest.mark.asyncio
async def test_search_returns_as_soon_as_amuled_reports_it_finished(enter: EnterClient) -> None:
    api = FakeAmuleApi(search_seconds={"keroro": 12})
    client = await enter(_client(api))

    await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=120)

    assert _progress_polls(api) == [0, 5, 10, 15]


@pytest.mark.asyncio
async def test_search_reads_its_progress_at_the_poll_interval_it_was_given(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi(search_seconds={"keroro": 7})
    client = await enter(_client(api, progress_poll_interval=timedelta(seconds=3)))

    await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=120)

    assert _progress_polls(api) == [0, 3, 6, 9]


@pytest.mark.asyncio
async def test_search_stops_waiting_at_its_budget_and_returns_what_it_holds(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi(progress={"state": "running"}, results=[_result()])
    client = await enter(_client(api))

    answer = await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=12)

    assert _progress_polls(api) == [0, 5, 10, 12]
    assert len(answer.reported_files) == 1


@pytest.mark.asyncio
async def test_search_never_stops_nor_frees_its_search(enter: EnterClient) -> None:
    """amuled expires a Kad search at 45 s, and stopping one takes it off Kad's list."""
    api = FakeAmuleApi(progress={"state": "running"})
    client = await enter(_client(api))

    await client.search(Keyword("keroro"), channel=Channel("kad"), budget_seconds=120)

    assert _paths(api, path="/api/v1/search/42/stop") == []
    assert [request for request in api.requests if request.method == "DELETE"] == []


@pytest.mark.asyncio
async def test_a_kad_search_is_widened_from_its_second_poll_until_kad_refuses(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi(progress={"state": "running"})
    answers = [httpx.Response(202)] * 4 + [error(409, code="kad_more_exhausted")]
    api.overrides[("POST", "/api/v1/search/42/more")] = lambda _: answers.pop(0)
    client = await enter(_client(api))

    await client.search(Keyword("keroro"), channel=Channel("kad"), budget_seconds=120)

    assert _seconds_after_start(api, method="POST", path="/api/v1/search/42/more") == [
        5,
        10,
        15,
        20,
        25,
    ]


@pytest.mark.asyncio
async def test_an_ed2k_search_is_never_widened(enter: EnterClient) -> None:
    api = FakeAmuleApi(progress={"state": "running"})
    client = await enter(_client(api))

    await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=120)

    assert _paths(api, path="/api/v1/search/42/more") == []


@pytest.mark.asyncio
async def test_a_failed_widening_leaves_the_search_standing(enter: EnterClient) -> None:
    """A reask on a search already finished answers 400 bad_request, an unreachable daemon."""
    api = FakeAmuleApi(progress={"state": "running"}, results=[_result()])
    api.overrides[("POST", "/api/v1/search/42/more")] = lambda _: error(400, code="bad_request")
    client = await enter(_client(api))

    answer = await client.search(Keyword("keroro"), channel=Channel("kad"), budget_seconds=120)

    assert len(answer.reported_files) == 1
    assert len(_paths(api, path="/api/v1/search/42/more")) == 1


@pytest.mark.asyncio
async def test_a_search_the_daemon_refuses_fails_its_channel(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/search")] = lambda _: error(
        400, code="amuled_rejected", message="not connected to any server"
    )
    client = await enter(_client(api))

    with pytest.raises(SearchFailedError, match="not connected to any server") as raised:
        await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=120)
    assert type(raised.value) is SearchFailedError


@pytest.mark.asyncio
async def test_a_search_reply_without_an_id_fails_its_channel(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/search")] = lambda _: httpx.Response(202, json={"query": "k"})
    client = await enter(_client(api))

    with pytest.raises(SearchFailedError):
        await client.search(Keyword("keroro"), channel=Channel("ed2k"), budget_seconds=120)


# --- status ----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_reads_the_channels_and_the_daemon_version(enter: EnterClient) -> None:
    api = FakeAmuleApi(
        status={
            "ec_connected": True,
            "ed2k": {"state": "connected", "high_id": False},
            "kad": {"state": "connecting"},
        },
        version={"daemon_version": "GIT rev. 3.0.1-773-g500293ba3"},
    )
    client = await enter(_client(api))

    status = await client.status()

    assert status.version == "GIT rev. 3.0.1-773-g500293ba3"
    assert status.channels == (
        ChannelStatus(channel=Channel("ed2k"), connected=True, connectable=False),
        ChannelStatus(channel=Channel("kad"), connected=False, connectable=None),
    )


@pytest.mark.parametrize("ec_connected", [{"ec_connected": False}, {}])
@pytest.mark.asyncio
async def test_status_without_amuled_behind_amuleapi_is_unreachable(
    *, ec_connected: dict[str, bool], enter: EnterClient
) -> None:
    # amuleapi answers from its cache with the last states: a dead amuled reads "connected".
    stale = {
        "ed2k": {"state": "connected", "high_id": True},
        "kad": {"state": "connected", "firewalled_tcp": False},
    }
    client = await enter(_client(FakeAmuleApi(status={**ec_connected, **stale})))

    with pytest.raises(ClientUnreachableError):
        await client.status()


@pytest.mark.asyncio
async def test_a_status_the_daemon_refuses_is_a_refused_read(enter: EnterClient) -> None:
    # A route a weekly aMule bump renamed: /version answers 404 not_found.
    api = FakeAmuleApi(status={"ec_connected": True})
    api.overrides[("GET", "/api/v1/version")] = lambda _: error(
        404, code="not_found", message="no route"
    )
    client = await enter(_client(api))

    with pytest.raises(ReadRejectedError, match="no route") as raised:
        await client.status()
    assert type(raised.value) is ReadRejectedError


# --- downloads -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_link_the_daemon_refuses_is_reported(enter: EnterClient) -> None:
    """The bulk envelope answers 2xx even when the one item inside it failed."""
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/downloads")] = lambda _: httpx.Response(
        207,
        json={
            "results": [
                {
                    "id": "ed2k://x",
                    "ok": False,
                    "error": {"code": "amuled_rejected", "message": "malformed"},
                }
            ]
        },
    )
    client = await enter(_client(api))

    with pytest.raises(DownloadRejectedError, match="malformed") as raised:
        await client.start(DownloadRequest(file=_KEY, filename="x", size_bytes=1))
    assert type(raised.value) is DownloadRejectedError


@pytest.mark.asyncio
async def test_a_bulk_envelope_without_an_outcome_is_reported(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/downloads")] = lambda _: httpx.Response(202, json={})
    client = await enter(_client(api))

    with pytest.raises(DownloadRejectedError):
        await client.start(DownloadRequest(file=_KEY, filename="x", size_bytes=1))


@pytest.mark.asyncio
async def test_downloads_drops_an_entry_with_no_usable_hash(enter: EnterClient) -> None:
    api = FakeAmuleApi(downloads=[{"size_bytes": 10}, {"hash": _HASH}])
    client = await enter(_client(api))

    downloads = await client.downloads()

    assert [download.file for download in downloads] == [_KEY]


@pytest.mark.asyncio
async def test_downloads_pages_the_shared_files_past_the_first_hundred(enter: EnterClient) -> None:
    """§7.5: the newest shared file is the one we wait for, and it is the one that falls out."""
    rows = [{"hash": f"{index:032x}", "name": f"{index}.avi"} for index in range(501)]
    api = FakeAmuleApi(shared=rows)
    client = await enter(_client(api))

    shared = await client.downloads()

    assert len(shared) == 501
    assert shared[-1].file.native_id == f"{500:032x}"
    # Keyset paging, never offset: a row removed mid-sweep must not shift the window (§7.5).
    sweep = _paths(api, path="/api/v1/shared")
    assert all(url.params.get("offset") is None for url in sweep)
    assert sweep[-1].params.get("after") == f"{499:032x}"


@pytest.mark.asyncio
async def test_downloads_asks_pages_of_the_size_it_was_given(enter: EnterClient) -> None:
    rows = [{"hash": f"{index:032x}", "name": f"{index}.avi"} for index in range(5)]
    api = FakeAmuleApi(shared=rows)
    client = await enter(_client(api, page_size=2))

    shared = await client.downloads()

    assert len(shared) == 5
    sweep = _paths(api, path="/api/v1/shared")
    assert [url.params.get("limit") for url in sweep] == ["2", "2", "2"]


@pytest.mark.asyncio
async def test_a_page_whose_last_row_has_no_anchor_stops_the_sweep(enter: EnterClient) -> None:
    rows: list[dict[str, object]] = [{"hash": f"{index:032x}"} for index in range(500)]
    rows[-1] = {"name": "anchorless"}
    api = FakeAmuleApi(shared=rows)
    client = await enter(_client(api))

    shared = await client.downloads()

    assert len(shared) == 499


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/v1/downloads", "/api/v1/shared"])
async def test_a_list_the_daemon_refuses_is_a_refused_read(
    *, path: str, enter: EnterClient
) -> None:
    api = FakeAmuleApi()
    api.overrides[("GET", path)] = lambda _: error(500, code="amuled_rejected", message="busy")
    client = await enter(_client(api))

    with pytest.raises(ReadRejectedError, match="busy") as raised:
        await client.downloads()
    assert type(raised.value) is ReadRejectedError


@pytest.mark.asyncio
async def test_a_list_without_its_envelope_is_unreachable_not_empty(enter: EnterClient) -> None:
    # Read as empty, it would restart every download it hides (stage 2, D13).
    api = FakeAmuleApi()
    api.overrides[("GET", "/api/v1/shared")] = lambda _: httpx.Response(200, json={"shared": 7})
    client = await enter(_client(api))

    with pytest.raises(ApiUnreachableError, match="/shared"):
        await client.downloads()


@pytest.mark.asyncio
async def test_start_refuses_a_file_of_another_network_without_asking(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))
    other = FileKey(network=cast(Network, "soulseek"), native_id="Keroro/095.avi")

    with pytest.raises(DownloadRejectedError, match="soulseek"):
        await client.start(DownloadRequest(file=other, filename="095.avi", size_bytes=10))

    assert api.added_links == []


@pytest.mark.asyncio
async def test_start_queues_the_files_ed2k_link(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))
    download_client: DownloadClient = client

    await download_client.start(
        DownloadRequest(file=_KEY, filename="Keroro 095.avi", size_bytes=10)
    )

    assert api.added_links == [f"ed2k://|file|Keroro%20095.avi|10|{_HASH}|/"]


@pytest.mark.asyncio
async def test_a_start_the_daemon_refuses_rejects_the_download(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/downloads")] = lambda _: httpx.Response(
        207, json={"results": [{"id": "ed2k://x", "ok": False}]}
    )
    client = await enter(_client(api))

    with pytest.raises(DownloadRejectedError):
        await client.start(DownloadRequest(file=_KEY, filename="Keroro.095.avi", size_bytes=10))


def _downloading(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "hash": _HASH,
        "size_bytes": 10,
        "completed_bytes": 4,
        "status": "downloading",
        "sources": {"total": 1, "transferring": 1},
    }
    row.update(overrides)
    return row


@pytest.mark.asyncio
async def test_a_cancel_deletes_the_download_by_its_hash_never_confirming_a_completed_one(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi(downloads=[_downloading()])
    client = await enter(_client(api))
    download_client: DownloadClient = client

    await download_client.cancel(_KEY)

    # Without ``confirmed_target``, amuled never deletes a completed file.
    deletes = [request for request in api.requests if request.method == "DELETE"]
    assert [(delete.url.path, delete.content) for delete in deletes] == [
        (f"/api/v1/downloads/{_HASH}", b"")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "code"),
    [
        ("waiting", "download_hashing"),
        ("hashing", "download_hashing"),
        ("completing", "download_completed"),
    ],
)
async def test_a_cancel_amuled_refuses_meanwhile_rejects_it_and_keeps_the_download(
    *, status: str, code: str, enter: EnterClient
) -> None:
    api = FakeAmuleApi(downloads=[_downloading(status=status)])
    client = await enter(_client(api))

    with pytest.raises(DownloadRejectedError, match=code) as raised:
        await client.cancel(_KEY)

    assert type(raised.value) is DownloadRejectedError
    assert [download.file for download in await client.downloads()] == [_KEY]


@pytest.mark.asyncio
async def test_a_cancel_of_a_file_of_another_network_asks_nothing(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))

    await client.cancel(FileKey(network=cast(Network, "soulseek"), native_id="Keroro/095.avi"))

    assert [request for request in api.requests if request.method == "DELETE"] == []


@pytest.mark.asyncio
async def test_downloads_reads_the_whole_queue_before_the_shared_files(enter: EnterClient) -> None:
    """Queue first: a file cleared between the two reads is then in /shared, not in neither."""
    api = FakeAmuleApi(downloads=[_downloading()])
    client = await enter(_client(api))

    downloads = await client.downloads()

    lists = ("/api/v1/downloads", "/api/v1/shared")
    assert [request.url.path for request in api.requests if request.url.path in lists] == [*lists]
    assert _paths(api, path="/api/v1/downloads")[0].params.get("status") == "all"
    assert downloads == (
        DownloadStatus(
            file=_KEY,
            bytes_done=4,
            size_bytes=10,
            completed=False,
            waiting_reason=None,
            failure_reason=None,
        ),
    )


@pytest.mark.asyncio
async def test_a_shared_file_the_queue_no_longer_lists_is_completed(enter: EnterClient) -> None:
    cleared = FileKey(network=Network.ED2K, native_id=f"{1:032x}")
    api = FakeAmuleApi(shared=[{"hash": cleared.native_id, "size_bytes": 10}])
    client = await enter(_client(api))

    downloads = await client.downloads()

    assert [(download.file, download.completed) for download in downloads] == [(cleared, True)]


@pytest.mark.asyncio
async def test_a_full_partfile_still_completing_is_not_completed_though_shared(
    enter: EnterClient,
) -> None:
    """amuled shares partfiles too: neither the bytes nor /shared say it is verified and moved."""
    api = FakeAmuleApi(
        downloads=[_downloading(completed_bytes=10, status="completing")],
        shared=[{"hash": _HASH, "size_bytes": 10}],
    )
    client = await enter(_client(api))

    downloads = await client.downloads()

    assert [(download.file, download.completed) for download in downloads] == [(_KEY, False)]


@pytest.mark.asyncio
async def test_downloads_drops_the_rows_without_a_usable_hash(enter: EnterClient) -> None:
    api = FakeAmuleApi(downloads=[{"status": "completed"}], shared=[{"size_bytes": 10}])
    client = await enter(_client(api))

    assert await client.downloads() == ()


def _source(ecid: int, **overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "ecid": ecid,
        "name": f"peer {ecid}",
        "user_hash": f"{ecid:032x}",
        "role": "downloading_from",
        "a4af": False,
        "download_state": "queued",
        "downloaded_bytes_session": 0,
    }
    row.update(overrides)
    return row


@pytest.mark.asyncio
async def test_sources_pages_every_client_of_the_download_past_the_first_hundred(
    enter: EnterClient,
) -> None:
    """Every list route returns 100 rows when `limit` is omitted (stage 4 spec, D7)."""
    api = FakeAmuleApi(clients={_HASH: [_source(ecid) for ecid in range(1, 601)]})
    client = await enter(_client(api))
    port: SourceClient = client

    readings = await port.sources(_KEY)

    assert len(readings) == 600
    assert readings[-1].source_name == "peer 600"
    # Keyset paging on the route's identity column, which is an integer here.
    sweep = _paths(api, path=f"/api/v1/downloads/{_HASH}/clients")
    assert [url.params.get("sort") for url in sweep] == ["ecid", "ecid"]
    assert all(url.params.get("offset") is None for url in sweep)
    assert sweep[-1].params.get("after") == "500"


@pytest.mark.asyncio
async def test_sources_ask_the_detail_of_only_the_rows_that_offer_us_the_file(
    enter: EnterClient,
) -> None:
    rows = [
        _source(1),
        _source(2, role="uploading_to"),
        _source(3, role="none", a4af=True),
    ]
    server = {"ed2k_user_id": 4242, "high_id": False, "server_ip": "176.103.48.36"}
    api = FakeAmuleApi(clients={_HASH: rows}, details={1: {**server, "server_port": 4184}})
    client = await enter(_client(api))

    readings = await client.sources(_KEY)

    assert [
        (reading.source_name, reading.role, reading.server, reading.connectable)
        for reading in readings
    ] == [
        (
            "peer 1",
            SourceRole.QUEUED,
            SourceServer(network=Network.ED2K, address="176.103.48.36:4184"),
            False,
        ),
        ("peer 3", SourceRole.STANDBY, None, None),
    ]
    asked = [r.url.path for r in api.requests if r.url.path.startswith("/api/v1/clients/")]
    assert asked == ["/api/v1/clients/1", "/api/v1/clients/3"]


@pytest.mark.asyncio
async def test_a_client_gone_between_the_list_and_its_detail_is_dropped(enter: EnterClient) -> None:
    """D7: a `404` on the detail drops that row only."""
    api = FakeAmuleApi(clients={_HASH: [_source(1), _source(2), _source(3)]})
    api.overrides[("GET", "/api/v1/clients/2")] = lambda _: error(
        404, code="not_found", message="no client with that ECID in the current snapshot"
    )
    client = await enter(_client(api))

    readings = await client.sources(_KEY)

    assert [reading.source_name for reading in readings] == ["peer 1", "peer 3"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "code", "raised"),
    [(503, "ec_unavailable", ClientUnreachableError), (500, "amuled_rejected", ReadRejectedError)],
)
async def test_any_other_failure_of_a_detail_fails_the_read(
    *, status: int, code: str, raised: type[Exception], enter: EnterClient
) -> None:
    api = FakeAmuleApi(clients={_HASH: [_source(1)]})
    api.overrides[("GET", "/api/v1/clients/1")] = lambda _: error(status, code=code)
    client = await enter(_client(api))

    with pytest.raises(raised):
        await client.sources(_KEY)


@pytest.mark.asyncio
async def test_two_rows_of_one_source_read_as_one(enter: EnterClient) -> None:
    """D7: a user hash is not unique among a client's simultaneous connections."""
    rows = [_source(1, user_hash="1f" * 16), _source(2, user_hash="1f" * 16)]
    api = FakeAmuleApi(clients={_HASH: rows})
    client = await enter(_client(api))

    readings = await client.sources(_KEY)

    assert [reading.source_name for reading in readings] == ["peer 1"]


@pytest.mark.asyncio
async def test_a_download_that_left_has_no_source(enter: EnterClient) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))

    assert await client.sources(_KEY) == ()

    assert len(_paths(api, path=f"/api/v1/downloads/{_HASH}/clients")) == 1


@pytest.mark.asyncio
async def test_a_refusal_other_than_a_missing_download_still_fails_the_read(
    enter: EnterClient,
) -> None:
    """`not_found` and `amuled_rejected` map to one class: the read tells them apart."""
    api = FakeAmuleApi(clients={_HASH: []})
    api.overrides[("GET", f"/api/v1/downloads/{_HASH}/clients")] = lambda _: error(
        500, code="amuled_rejected"
    )
    client = await enter(_client(api))

    with pytest.raises(ReadRejectedError) as raised:
        await client.sources(_KEY)
    assert type(raised.value) is ReadRejectedError


@pytest.mark.asyncio
async def test_sources_of_a_file_of_another_network_are_none_without_asking(
    enter: EnterClient,
) -> None:
    api = FakeAmuleApi()
    client = await enter(_client(api))

    assert (
        await client.sources(FileKey(network=cast(Network, "soulseek"), native_id="Keroro/095.avi"))
        == ()
    )

    assert [request.url.path for request in api.requests if "clients" in request.url.path] == []
