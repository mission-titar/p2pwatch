import json
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any, Protocol, Self
from urllib.request import ProxyHandler, build_opener

READY_BODY = b'{"status":"ok","ec_connected":true,"snapshot_ready":true}'
TOKEN = "token-of-the-fake"
_UNAUTHORIZED_BODY = b'{"error":{"code":"unauthorized","message":"invalid or expired token"}}'
_INVALID_CREDENTIALS_BODY = b'{"error":{"code":"invalid_credentials","message":"bad password"}}'


@dataclass(kw_only=True, frozen=True)
class ApiRequest:
    line: str
    authorization: str | None
    body: bytes


class Route(Protocol):
    def __call__(self, request: ApiRequest) -> tuple[int, bytes]: ...


class FakeAmuleApiServer:
    """amuleapi on a loopback port: GET of the health answers ``health_status`` and ``health_body``,
    POST logs in with ``password`` for ``login_body``, else ``token``, GET and PATCH of the
    preferences answer ``preferences_status`` and ``preferences_body`` to ``token``'s bearer;
    ``raw_reply``'s bytes, or no answer while ``is_holding``, replace any; records each request."""

    def __init__(self) -> None:
        self.health_status = 200
        self.health_body = READY_BODY
        self.password = "s3cret"
        self.token = TOKEN
        self.login_body: bytes | None = None
        self.preferences_status = 200
        self.preferences_body = b'{"connection":{"tcp_port":40123,"udp_port":40123}}'
        self.raw_reply: bytes | None = None
        self.is_holding = False
        self.requests: list[ApiRequest] = []
        self._released = Event()
        self._server = _AmuleApiHttpServer(
            ("127.0.0.1", 0),
            fake=self,
            released=self._released,
            login=self._login,
            preferences=self._preferences,
        )
        host, bound_port = self._server.server_address[:2]
        self.api_url = f"http://{host!s}:{bound_port}"
        self.url_opener = build_opener(ProxyHandler({}))  # direct, whatever HTTP_PROXY says
        # Polled every 10 ms, not 0.5 s: shutdown waits for the next poll.
        self._thread = Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01})

    @property
    def request_lines(self) -> list[str]:
        return [request.line for request in self.requests]

    def _login(self, request: ApiRequest) -> tuple[int, bytes]:
        if json.loads(request.body).get("password") != self.password:
            return 401, _INVALID_CREDENTIALS_BODY
        if self.login_body is not None:
            return 200, self.login_body
        return 200, json.dumps({"token": self.token, "role": "admin"}).encode()

    def _preferences(self, request: ApiRequest) -> tuple[int, bytes]:
        if request.authorization != f"Bearer {self.token}":
            return 401, _UNAUTHORIZED_BODY
        return self.preferences_status, self.preferences_body

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._released.set()
        self._server.shutdown()
        self._thread.join()
        self._server.server_close()


class _AmuleApiHttpServer(ThreadingHTTPServer):
    """Serves ``fake``, which each of its requests reads, and the fake's ``released`` and routes."""

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        fake: FakeAmuleApiServer,
        released: Event,
        login: Route,
        preferences: Route,
    ) -> None:
        super().__init__(server_address, _AmuleApiRequestHandler)
        self.fake = fake
        self.released = released
        self.login = login
        self.preferences = preferences


class _AmuleApiRequestHandler(BaseHTTPRequestHandler):
    """Answers each request from its server's fake."""

    server: _AmuleApiHttpServer

    def do_GET(self) -> None:
        fake = self.server.fake
        if self.path == "/api/v1/preferences":
            self._answer(self.server.preferences)
            return
        self._answer(lambda request: (fake.health_status, fake.health_body))

    def do_POST(self) -> None:
        self._answer(self.server.login)

    def do_PATCH(self) -> None:
        self._answer(self.server.preferences)

    def _answer(self, route: Route) -> None:
        fake = self.server.fake
        request = ApiRequest(
            line=self.requestline,
            authorization=self.headers.get("Authorization"),
            body=self.rfile.read(int(self.headers.get("Content-Length", 0))),
        )
        fake.requests.append(request)
        if fake.is_holding:
            self.server.released.wait()
            return
        if fake.raw_reply is not None:
            self.wfile.write(fake.raw_reply)
            return
        status, body = route(request)
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the requests are recorded instead."""
