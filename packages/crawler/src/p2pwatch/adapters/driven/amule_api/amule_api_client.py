"""Drives ``amuled`` over amuleapi, implementing ``SearchClient``, ``StatusClient``,
``DownloadClient`` and ``SourceClient``.

``search()`` waits for its own search and paces its starts by the networks' rules, from the
latest starts kept in its store, so a client built anew, at the node's start for example, keeps
the spacing of the client before it. Beyond pacing, no retry but the single re-login a ``401``
mandates and Kad's "already on search list": the adapter signals, the caller decides.
"""

import asyncio
import json
import logging
import math
import re
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import timedelta
from typing import Any, Protocol, Self

import httpx

from p2pwatch.adapters.driven.amule_api.errors import (
    ApiAuthError,
    ApiKadExhaustedError,
    ApiNotFoundError,
    ApiRejectedError,
    ApiUnreachableError,
    error_from_response,
)
from p2pwatch.adapters.driven.amule_api.mapping import (
    map_client_status,
    map_download_status,
    map_search_results,
    map_shared_download,
    map_source,
    merge_duplicate_sources,
    offering_source_ecid,
)
from p2pwatch.application.ports.driven.download_client import DownloadClient
from p2pwatch.application.ports.driven.monotonic_clock import MonotonicClock
from p2pwatch.application.ports.driven.search_client import SearchClient
from p2pwatch.application.ports.driven.search_start_reader import SearchStartReader
from p2pwatch.application.ports.driven.search_start_writer import SearchStartWriter
from p2pwatch.application.ports.driven.source_client import SourceClient
from p2pwatch.application.ports.driven.status_client import StatusClient
from p2pwatch.application.ports.driven.wall_clock import WallClock
from p2pwatch.domain.client_errors import (
    ClientError,
    DownloadRejectedError,
    ReadRejectedError,
    SearchFailedError,
)
from p2pwatch.domain.download.request import DownloadRequest
from p2pwatch.domain.download.status import DownloadStatus
from p2pwatch.domain.ed2k_link import build_ed2k_link
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Channel, ClientName, Keyword
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.persisted_wait import remaining_wait
from p2pwatch.domain.search.answer import SearchAnswer
from p2pwatch.domain.search.latest_search_start import LatestSearchStart
from p2pwatch.domain.source import SourceReading
from p2pwatch.domain.status_reading import ClientStatus
from p2pwatch.domain.store_error import StoreError

ED2K = Channel("ed2k")
KAD = Channel("kad")
_SEARCH_TYPES = {ED2K: "global", KAD: "kad"}
# The channels every client of amuleapi searches, known before any is built.
CHANNELS = tuple(_SEARCH_TYPES)

# The scope of eD2k's spacing: the whole channel, where Kad spaces each Kad word apart.
_ED2K_SCOPE = ""

# Least time between two ed2k starts, and between two Kad starts on one Kad word: rules of the
# networks, not settings, since a key would invite lowering them until the ban.
START_SPACING = timedelta(seconds=60)

# Kad's keyword separators (aMule `SearchManager.h:128`).
_KAD_SEPARATORS = re.compile(r'[ ()\[\]{}<>,._\-!?:;\\/"]')

# Kad refuses a Kad word still on its search list: "not yet", someone else holds it.
_KAD_WORD_HELD = "already on search list"

# amuleapi locks an IP out for 300 s after 5 refused logins in 60 s: one a minute at most,
# doubled at each refusal, so a password corrected meanwhile waits 30 min at most.
_FIRST_WAIT_AFTER_A_REFUSED_LOGIN = timedelta(minutes=1)
_LONGEST_WAIT_AFTER_A_REFUSED_LOGIN = timedelta(minutes=30)

# One call at its worst, each request bounded: its login or the one it waited behind, its
# request, then on a refused token the same login again and the request resent.
REQUESTS_PER_CALL = 4

_logger = logging.getLogger(__name__)


class TransportFactory(Protocol):
    def __call__(self) -> httpx.AsyncBaseTransport: ...


class AmuleApiClient(SearchClient, DownloadClient, SourceClient, StatusClient):
    def __init__(
        self,
        host: str,
        *,
        client_name: ClientName,
        port: int,
        password: str,
        timeout_seconds: float,
        request_bound_seconds: float,
        page_size: int,
        progress_poll_interval: timedelta,
        monotonic_clock: MonotonicClock,
        wall_clock: WallClock,
        search_start_writer: SearchStartWriter,
        search_start_reader: SearchStartReader,
        transport_factory: TransportFactory,
    ) -> None:
        """Reads the latest search starts of ``client_name`` once, here, to space its first ones;
        ``search_start_writer`` keeps each start this client makes."""
        self._base_url = f"http://{host}:{port}/api/v1"
        self._password = password
        self._timeout_seconds = timeout_seconds  # each phase: the connect, the write, each read
        self._request_bound_seconds = request_bound_seconds  # the whole request, its phases in all
        self._page_size = page_size
        self._progress_poll_interval = progress_poll_interval
        # One transport per session: closing a session closes its transport.
        self._transport_factory = transport_factory
        self._monotonic_clock = monotonic_clock
        self._wall_clock = wall_clock
        self._client_name = client_name
        self._search_start_writer = search_start_writer
        self._http: httpx.AsyncClient | None = None
        self._entered = False  # a call reaches amuled only inside the client's async with
        self._closed = False
        self._login_lock = asyncio.Lock()
        self._login_count = 0  # lets a call rejected with 401 tell whether another renewed it
        self._logins_ended = 0  # lets a call queued on the lock tell whether a login ended ahead
        self._next_login_at: MonotonicInstant | None = None  # set by a refused login
        self._wait_after_a_refusal = _FIRST_WAIT_AFTER_A_REFUSED_LOGIN
        # Held from an ed2k start to its end: aMule's core keeps one ed2k search anchor.
        self._ed2k_lock = asyncio.Lock()
        # By channel and scope; on Kad, a keyword without a Kad word is a scope kept in memory.
        self._next_start_by_scope = self._next_starts_from(search_start_reader)
        self._keywords_without_kad_word: set[Keyword] = set()

    def _next_starts_from(
        self, search_start_reader: SearchStartReader
    ) -> dict[tuple[Channel, str], MonotonicInstant]:
        """When each scope may start again after its stored start, never more than a spacing from
        now; nothing when the store cannot be read."""
        try:
            starts = search_start_reader.read_latest_starts(self._client_name)
        except StoreError as error:
            _logger.error("latest search starts not read (%s): the first starts not spaced", error)
            return {}
        monotonic_now, wall_now = self._monotonic_clock.now(), self._wall_clock.now()
        return {
            (start.channel, start.scope): monotonic_now
            + remaining_wait(start.started_at, duration=START_SPACING, now=wall_now)
            for start in starts
        }

    def channels(self) -> tuple[Channel, ...]:
        return CHANNELS

    @property
    def request_bound(self) -> timedelta:
        """The longest one request lasts, its phases in all, such as 60 s: the jobs' time limits
        count it."""
        return timedelta(seconds=self._request_bound_seconds)

    async def _connect(self) -> httpx.AsyncClient:
        """The session, opened and logged in if there is none. Serialized: callers arriving
        during a login wait for it and share its outcome, rather than open a session each."""
        if not self._entered:
            raise RuntimeError("amuleapi client never entered: called outside its async with")
        logins_ended = self._logins_ended
        async with self._login_lock:
            if self._closed:
                raise ApiUnreachableError("amuleapi client closed")
            if self._http is not None:
                return self._http
            if not self._password:
                raise ApiAuthError("empty amuleapi password (refused before asking the daemon)")
            http = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=httpx.Timeout(self._timeout_seconds),
                transport=self._transport_factory(),
            )
            try:
                await self._login(http, logins_ended=logins_ended)
            except (
                BaseException
            ):  # a cancelled login too: a time limit or the shutdown cuts an iteration
                await http.aclose()
                raise
            self._http = http
            return http

    async def __aenter__(self) -> Self:
        """Logs in at startup, tolerating an amuled not listening yet, as both containers start
        together, and a refused password, which the status reading alerts on."""
        self._entered = True
        try:
            await self._connect()
        except ApiUnreachableError as error:
            _logger.warning("amuled unreachable at startup (%s): tolerated, the jobs retry", error)
        except ApiAuthError as error:
            _logger.warning("login refused at startup (%s): tolerated", error)
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        """Revokes the token, then closes the session for good, after any login in flight.
        Bypasses the 401 rule: a rejected logout means the session is already gone."""
        async with self._login_lock:
            self._closed = True
            http, self._http = self._http, None
        if http is None:
            return
        with suppress(ApiUnreachableError):
            await _send(
                http,
                method="POST",
                path="/auth/logout",
                bound_seconds=self._request_bound_seconds,
            )
        await http.aclose()

    async def search(
        self, keyword: Keyword, *, channel: Channel, budget_seconds: float
    ) -> SearchAnswer:
        """Waits for the network's next allowed start, then polls until amuled reports the search
        finished or ``budget_seconds`` after its start. Never stops nor frees it: amuled does."""
        with _refusal_as(SearchFailedError):
            search_type = _SEARCH_TYPES[channel]
            if search_type == "kad":
                search_id = await self._start_kad(keyword, budget_seconds=budget_seconds)
                if search_id is None:
                    return SearchAnswer(reported_files=(), skipped_result_count=0)
                await self._await_end(search_id, budget_seconds=budget_seconds, widen=True)
            else:
                async with self._ed2k_lock:
                    next_start = self._next_start_by_scope.get((ED2K, _ED2K_SCOPE))
                    if next_start is not None:
                        await self._sleep_until(next_start)
                    self._reserve(ED2K, scope=_ED2K_SCOPE, start=self._monotonic_clock.now())
                    search_id = await self._post_search(keyword, search_type=search_type)
                    await self._await_end(search_id, budget_seconds=budget_seconds, widen=False)
            rows = await self._collect(f"/search/{search_id}/results", list_key="results")
            reported_files, skipped_result_count = map_search_results(rows, keyword=keyword)
            return SearchAnswer(
                reported_files=reported_files, skipped_result_count=skipped_result_count
            )

    async def _start_kad(self, keyword: Keyword, *, budget_seconds: float) -> int | None:
        """Starts in the Kad word's next free slot, reserved before sleeping; ``None`` without a
        Kad word. A held Kad word is retried each poll, for one budget from the first attempt."""
        kad_word = kad_word_of(keyword)
        # A keyword without a Kad word splits on a separator or is under 3 bytes: never a Kad word.
        scope_key = (KAD, kad_word or keyword)
        now = self._monotonic_clock.now()
        slot = max(now, self._next_start_by_scope.get(scope_key, now))
        if kad_word is None:
            self._next_start_by_scope[scope_key] = slot + START_SPACING
        else:
            self._reserve(KAD, scope=kad_word, start=slot)
        await self._sleep_until(slot)
        if kad_word is None:
            if keyword not in self._keywords_without_kad_word:
                self._keywords_without_kad_word.add(keyword)
                _logger.info("no Kad word in %r (no word of 3 bytes): not searched on Kad", keyword)
            return None
        give_up_at = self._monotonic_clock.now() + timedelta(seconds=budget_seconds)
        while True:
            try:
                return await self._post_search(keyword, search_type="kad")
            except ApiRejectedError as refusal:
                remaining = give_up_at - self._monotonic_clock.now()
                if _KAD_WORD_HELD not in str(refusal) or remaining <= timedelta(0):
                    raise
                await self._monotonic_clock.sleep(min(self._progress_poll_interval, remaining))

    def _reserve(self, channel: Channel, *, scope: str, start: MonotonicInstant) -> None:
        """Spaces the scope's next start from ``start`` and keeps ``start`` in the store, on the
        wall clock; a store that refuses it is logged and the search goes on."""
        self._next_start_by_scope[channel, scope] = start + START_SPACING
        started_at = self._wall_clock.now() + (start - self._monotonic_clock.now())
        latest_start = LatestSearchStart(channel=channel, scope=scope, started_at=started_at)
        try:
            self._search_start_writer.set_latest_start(self._client_name, start=latest_start)
        except StoreError as error:
            _logger.error(
                "search start not written (%s): a client built anew may start early", error
            )

    async def _sleep_until(self, moment: MonotonicInstant) -> None:
        delay = moment - self._monotonic_clock.now()
        if delay > timedelta(0):
            await self._monotonic_clock.sleep(delay)

    async def _await_end(self, search_id: int, *, budget_seconds: float, widen: bool) -> None:
        """Polls until amuled reports the search finished, or ``budget_seconds`` after now."""
        deadline = self._monotonic_clock.now() + timedelta(seconds=budget_seconds)
        polls = 0
        while await self._search_state(search_id) != "finished":
            remaining = deadline - self._monotonic_clock.now()
            if remaining <= timedelta(0):
                break
            if widen and polls:  # first poll: Kad has queried nobody yet, a reask is wasted
                widen = await self._widen(search_id)
            polls += 1
            await self._monotonic_clock.sleep(min(self._progress_poll_interval, remaining))

    async def status(self) -> ClientStatus:
        """Raises unreachable unless amuleapi reaches amuled: otherwise it answers from its cache,
        and a dead amuled would read as connected."""
        with _refusal_as(ReadRejectedError):
            status = await self._call("GET", path="/status")
            if status.get("ec_connected") is not True:
                raise ApiUnreachableError("GET /status: amuleapi does not reach amuled")
            return map_client_status(status, version=await self._call("GET", path="/version"))

    async def start(self, request: DownloadRequest) -> None:
        """Queues the file by its ed2k link. The route is a bulk one, so a refused link comes back
        per item INSIDE a 2xx: the envelope reports the failure, never the status code."""
        with _refusal_as(DownloadRejectedError):
            if request.file.network is not Network.ED2K:
                raise DownloadRejectedError(
                    f"aMule downloads ed2k files only, not {request.file.network}"
                )
            link = build_ed2k_link(
                request.filename, size_bytes=request.size_bytes, native_id=request.file.native_id
            )
            envelope = await self._call("POST", path="/downloads", body={"links": [link]})
            outcomes = envelope.get("results")
            outcome = outcomes[0] if isinstance(outcomes, list) and outcomes else None
            if not isinstance(outcome, dict) or outcome.get("ok") is not True:
                raise DownloadRejectedError(
                    f"POST /downloads refused the link: {_outcome_reason(outcome)}"
                )

    async def cancel(self, file: FileKey) -> None:
        """Deletes the partfile, never a completed file, which ``DELETE`` keeps unless confirmed;
        amuled refuses one it is hashing or completing."""
        await self._call_on_download(file, method="DELETE")

    async def resume(self, file: FileKey) -> None:
        """Resumes a file stopped or paused, which completes a failed completion once its cause is
        gone, but leaves a file in error so (lot 5, C3 and C4)."""
        await self._call_on_download(file, method="PATCH", body={"action": "resume"})

    async def _call_on_download(
        self, file: FileKey, *, method: str, body: dict[str, Any] | None = None
    ) -> None:
        """One call on the download of ``file``, a refusal raised as ``DownloadRejectedError``; a
        file of another network, or a ``404``, is one amuled does not hold."""
        with _refusal_as(DownloadRejectedError):
            if file.network is not Network.ED2K:
                return
            try:
                await self._call(method, path=f"/downloads/{file.native_id}", body=body)
            except ApiNotFoundError:
                return

    async def downloads(self) -> tuple[DownloadStatus, ...]:
        """The queue with its completed entries, then the shared files it no longer lists. Queue
        first: a file cleared between the two reads is then shared, not missing from both."""
        with _refusal_as(ReadRejectedError):
            rows = await self._collect("/downloads", list_key="downloads", params={"status": "all"})
            queue = [status for row in rows if (status := map_download_status(row)) is not None]
            listed = {status.file for status in queue}
            shared = [
                status
                for row in await self._collect("/shared", list_key="shared")
                if (status := map_shared_download(row)) is not None and status.file not in listed
            ]
            return (*queue, *shared)

    async def sources(self, file: FileKey) -> tuple[SourceReading, ...]:
        """The download's clients that offer us the file, each with its detail; none once it
        left. One detail call per source: only the detail names its server (D7)."""
        with _refusal_as(ReadRejectedError):
            if file.network is not Network.ED2K:
                return ()
            try:
                rows = await self._collect(
                    f"/downloads/{file.native_id}/clients", list_key="clients", keyset_column="ecid"
                )
            except ApiNotFoundError:
                return ()
            readings: list[SourceReading] = []
            for row in rows:
                ecid = offering_source_ecid(row)
                if ecid is None:
                    continue
                try:
                    detail = await self._call("GET", path=f"/clients/{ecid}")
                except ApiNotFoundError:
                    continue  # the client left between the list and its detail
                readings.append(map_source(row, detail=detail))
            return merge_duplicate_sources(readings)

    async def _post_search(self, keyword: Keyword, *, search_type: str) -> int:
        envelope = await self._call(
            "POST", path="/search", body={"query": keyword, "type": search_type}
        )
        search_id = envelope.get("search_id")
        if not isinstance(search_id, int) or isinstance(search_id, bool):
            raise ApiRejectedError("POST /search answered without a search_id")
        return search_id

    async def _search_state(self, search_id: int) -> object:
        """``progress.state``, read with zero rows: the envelope travels with the results."""
        envelope = await self._call("GET", path=f"/search/{search_id}/results", params={"limit": 0})
        progress = envelope.get("progress")
        return progress.get("state") if isinstance(progress, dict) else None

    async def _widen(self, search_id: int) -> bool:
        """Asks Kad for more; ``False`` once it refuses or fails, the search standing either way.
        A reask on a finished search answers ``400 bad_request``, mapped to unreachable."""
        try:
            await self._call("POST", path=f"/search/{search_id}/more")
        except ApiKadExhaustedError:
            return False
        except (ApiRejectedError, ApiUnreachableError) as failure:
            _logger.info("widening Kad search %d failed (%s)", search_id, failure)
            return False
        return True

    # --- transport --------------------------------------------------------------------------

    async def _call(
        self,
        method: str,
        *,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """One request on the session, opened first if there is none, decoded into a JSON object."""
        self._refuse_while_the_login_waits()  # a session kept would send its refused token
        http = self._http if self._http is not None else await self._connect()
        return await self._send_with_relogin(
            http, method=method, path=path, body=body, params=params
        )

    async def _send_with_relogin(
        self,
        http: httpx.AsyncClient,
        *,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Sends, renewing the token ONCE on a 401. Never twice: amuleapi locks an IP out for
        300 s after 30 rejected tokens, and only a successful login clears that state."""
        login_count = self._login_count
        response = await _send(
            http,
            method=method,
            path=path,
            bound_seconds=self._request_bound_seconds,
            body=body,
            params=params,
        )
        if response.status_code == httpx.codes.UNAUTHORIZED:
            logins_ended = self._logins_ended
            async with self._login_lock:
                if self._closed:
                    raise ApiUnreachableError("amuleapi client closed")
                if self._login_count == login_count:  # no other call renewed it meanwhile
                    await self._login(http, logins_ended=logins_ended)
            response = await _send(
                http,
                method=method,
                path=path,
                bound_seconds=self._request_bound_seconds,
                body=body,
                params=params,
            )
        if not response.is_success:
            raise error_from_response(response)
        return _decode(response)

    async def _login(self, http: httpx.AsyncClient, *, logins_ended: int) -> None:
        """Mints a token and arms the Authorization header (the bearer wins over the cookie); fails
        at once while a refusal's wait runs, or behind a login failed since ``logins_ended``."""
        self._refuse_while_the_login_waits()
        if self._logins_ended != logins_ended:  # each would wait a bound per call queued ahead
            raise ApiUnreachableError("POST /auth/login: the login this call waited for failed")
        try:
            response = await _send(
                http,
                method="POST",
                path="/auth/login",
                bound_seconds=self._request_bound_seconds,
                body={"password": self._password},
                params={"include_token": "true"},
            )
        finally:
            self._logins_ended += 1  # a cut one too; the rest of this method awaits nothing
        if response.status_code == httpx.codes.UNAUTHORIZED:
            wait = self._wait_after_a_refusal
            self._next_login_at = self._monotonic_clock.now() + wait
            self._wait_after_a_refusal = min(2 * wait, _LONGEST_WAIT_AFTER_A_REFUSED_LOGIN)
            raise _password_refused(next_login_in=wait)
        if not response.is_success:
            raise error_from_response(response)
        token = _decode(response).get("token")
        if not isinstance(token, str) or not token:
            raise ApiAuthError("POST /auth/login answered without a token")
        http.headers["Authorization"] = f"Bearer {token}"
        self._login_count += 1
        self._next_login_at, self._wait_after_a_refusal = None, _FIRST_WAIT_AFTER_A_REFUSED_LOGIN

    def _refuse_while_the_login_waits(self) -> None:
        """Raises the refusal at once until the next login, without asking amuleapi."""
        if self._next_login_at is None:
            return
        left = self._next_login_at - self._monotonic_clock.now()
        if left > timedelta(0):
            raise _password_refused(next_login_in=left)

    async def _collect(
        self,
        path: str,
        *,
        list_key: str,
        params: dict[str, Any] | None = None,
        keyset_column: str = "hash",
    ) -> list[Any]:
        """Sweeps a whole list route by KEYSET paging on its ``keyset_column``, the only one
        ``after`` accepts. Never ``offset``: it is a position, so a row deleted below the cursor
        is skipped and then reported by nothing."""
        rows: list[Any] = []
        page_params = {**(params or {}), "sort": keyset_column, "limit": self._page_size}
        while True:
            envelope = await self._call("GET", path=path, params=page_params)
            page = envelope.get(list_key)
            if not isinstance(page, list):  # an under-report would restart what it hides
                raise ApiUnreachableError(f"GET {path} answered without its {list_key!r} list")
            rows.extend(page)
            if len(page) < self._page_size:
                return rows
            anchor = page[-1].get(keyset_column) if isinstance(page[-1], dict) else None
            if not isinstance(anchor, str | int):
                return rows  # no anchor to advance on: stop rather than re-read page one
            page_params = {**page_params, "after": anchor}


@contextmanager
def _refusal_as(port_error: type[ClientError]) -> Iterator[None]:
    """A refusal raised as ``port_error``, the operation's own, its message kept."""
    try:
        yield
    except ApiRejectedError as refusal:
        raise port_error(str(refusal)) from refusal


async def _send(
    http: httpx.AsyncClient,
    *,
    method: str,
    path: str,
    bound_seconds: float,
    body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
) -> httpx.Response:
    """One HTTP roundtrip, its answer read whole within ``bound_seconds``. A transport failure or
    the bound's expiry is an unreachable daemon, never a bug."""
    try:
        async with asyncio.timeout(bound_seconds):
            return await http.request(method, path, json=body, params=params)
    except httpx.HTTPError as failure:
        raise ApiUnreachableError(f"{method} {path}: {failure}") from failure
    except TimeoutError as expiry:
        raise ApiUnreachableError(
            f"{method} {path}: no whole answer within {bound_seconds:g} s"
        ) from expiry


def _password_refused(*, next_login_in: timedelta) -> ApiAuthError:
    seconds = math.ceil(next_login_in.total_seconds())
    return ApiAuthError(f"amuleapi refused the admin password: the next login in {seconds} s")


def _decode(response: httpx.Response) -> dict[str, Any]:
    """A 2xx body → its JSON object. A 204 carries none; anything unreadable is a dead hop."""
    if not response.content:
        return {}
    try:
        decoded_body = json.loads(response.content)
    except (ValueError, RecursionError) as failure:  # JSONDecodeError is a ValueError
        raise ApiUnreachableError(f"{response.request.url.path}: unreadable body") from failure
    return decoded_body if isinstance(decoded_body, dict) else {}


def kad_word_of(keyword: Keyword) -> str | None:
    """Kad's key for a keyword search: its first word of 3 UTF-8 bytes or more, lowercased
    (aMule ``SearchManager.cpp:283-292``)."""
    words = _KAD_SEPARATORS.split(keyword)
    return next((word.lower() for word in words if len(word.encode()) >= 3), None)


def _outcome_reason(outcome: dict[str, Any] | None) -> str:
    """The per-item error message of a bulk envelope, or a safe label if it carries none."""
    error = outcome.get("error") if isinstance(outcome, dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    return message if isinstance(message, str) else "no per-item outcome reported"
