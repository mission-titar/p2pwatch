import json
from collections.abc import Mapping
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any, Self
from urllib.request import ProxyHandler, build_opener


class FakeGithubServer:
    """GitHub's REST API on a loopback port: set answers by (request path, Accept), 404 otherwise,
    or no answer while ``is_holding``.

    Records each request's path and headers."""

    def __init__(self) -> None:
        self.answers_by_path_and_accept: dict[tuple[str, str], tuple[int, bytes]] = {}
        self.requests: list[tuple[str, Message]] = []
        self.is_holding = False
        self._released = Event()
        self._server = _GithubHttpServer(("127.0.0.1", 0), fake=self, released=self._released)
        host, port = self._server.server_address[:2]
        self.api_url = f"http://{host!s}:{port}"
        self.url_opener = build_opener(ProxyHandler({}))  # direct, whatever HTTP_PROXY says
        self._thread = Thread(target=self._server.serve_forever)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._released.set()
        self._server.shutdown()
        self._thread.join()
        self._server.server_close()

    def answer_json(self, path: str, *, document: Mapping[str, Any]) -> None:
        self.answers_by_path_and_accept[(path, "application/vnd.github+json")] = (
            200,
            json.dumps(document).encode(),
        )

    def answer_raw(self, path: str, *, status: int, body: bytes) -> None:
        self.answers_by_path_and_accept[(path, "application/vnd.github.raw+json")] = (status, body)


class _GithubHttpServer(ThreadingHTTPServer):
    """Serves ``fake``, which each of its requests reads, and the fake's ``released``."""

    def __init__(
        self, server_address: tuple[str, int], *, fake: FakeGithubServer, released: Event
    ) -> None:
        super().__init__(server_address, _GithubRequestHandler)
        self.fake = fake
        self.released = released


class _GithubRequestHandler(BaseHTTPRequestHandler):
    """Answers each GET from its server's fake."""

    server: _GithubHttpServer

    def do_GET(self) -> None:
        fake = self.server.fake
        fake.requests.append((self.path, self.headers))
        if fake.is_holding:
            self.server.released.wait()
            return
        accept = self.headers["Accept"]
        status, body = fake.answers_by_path_and_accept.get(
            (self.path, accept), (404, b'{"message": "Not Found"}')
        )
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the requests are recorded instead."""
