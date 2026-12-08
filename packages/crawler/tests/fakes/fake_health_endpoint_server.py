from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from typing import Any, Self
from urllib.request import ProxyHandler, build_opener


class FakeHealthEndpointServer:
    """The webui's ``/health`` on a loopback port: each GET answers ``status``, ``raw_reply``'s
    bytes in its place, or nothing while ``is_holding``; records each request line."""

    def __init__(self) -> None:
        self.status = 200
        self.raw_reply: bytes | None = None
        self.is_holding = False
        self.request_lines: list[str] = []
        self._released = Event()
        self._server = _HealthEndpointHttpServer(
            ("127.0.0.1", 0), fake=self, released=self._released
        )
        self.port: int = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/health"
        self.url_opener = build_opener(ProxyHandler({}))  # direct, whatever HTTP_PROXY says
        # Polled every 10 ms, not 0.5 s: shutdown waits for the next poll.
        self._thread = Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01})

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._released.set()
        self._server.shutdown()
        self._thread.join()
        self._server.server_close()


class _HealthEndpointHttpServer(ThreadingHTTPServer):
    """Serves ``fake``, which each of its requests reads, and the fake's ``released``."""

    def __init__(
        self, server_address: tuple[str, int], *, fake: FakeHealthEndpointServer, released: Event
    ) -> None:
        super().__init__(server_address, _HealthEndpointRequestHandler)
        self.fake = fake
        self.released = released


class _HealthEndpointRequestHandler(BaseHTTPRequestHandler):
    """Answers each GET from its server's fake."""

    server: _HealthEndpointHttpServer

    def do_GET(self) -> None:
        fake = self.server.fake
        fake.request_lines.append(self.requestline)
        if fake.is_holding:
            self.server.released.wait()
            return
        if fake.raw_reply is not None:
            self.wfile.write(fake.raw_reply)
            return
        self.send_response(fake.status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        """Silent: the requests are recorded instead."""
