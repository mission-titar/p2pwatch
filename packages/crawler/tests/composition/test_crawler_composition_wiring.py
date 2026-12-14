"""The real assembly, run against the amuleapi fake on a loopback socket: what no unit test sees."""

import asyncio
import gc
import json
import logging
import re
import signal
import threading
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.server import ThreadingHTTPServer
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from p2pwatch.adapters.driven.amule_api.amule_api_client import REQUESTS_PER_CALL
from p2pwatch.adapters.driven.observability.observability_event_dispatcher import (
    ObservabilityEventDispatcher,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_backoff_state_store import (
    SqliteBackoffStateStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_id_store import SqliteNodeIdStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_search_start_store import (
    SqliteSearchStartStore,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_tracked_download_store import (
    SqliteTrackedDownloadStore,
)
from p2pwatch.adapters.driven.system_wall_clock import SystemWallClock
from p2pwatch.application.steps.catalog_reevaluator import CatalogReevaluator
from p2pwatch.composition.crawler_composition import CrawlerComposition
from p2pwatch.domain.download.states import DownloadState, FailureReason
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Channel, ClientName, NodeId
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.search.backoff import BackoffKey, BackoffState
from p2pwatch.domain.search.latest_search_start import LatestSearchStart
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError
from tests.fakes.fake_amule_api import PASSWORD, FakeAmuleApi, error
from tests.fakes.fake_amule_api_server import FakeAmuleApiServer
from tests.fakes.fake_notification_sink import FakeNotificationSink
from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.adapters.driven.persistence_sqlite.older_catalog import (
    catalog_scope_at,
    local_scope_at,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    local_scope,
    reader_scope,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    pre_migration_copies,
)
from tests.support.catalog_rows import (
    decision_node_ids,
    insert_decision,
    insert_file,
    insert_observation,
    observation_node_ids,
    source_variant_node_ids,
)

_DEPLOY = Path(__file__).resolve().parents[4] / "deploy"
_MATCHER = _DEPLOY / "matcher.yml"
_SHIPPED_TARGETS = _DEPLOY / "targets.yml"
_TARGET_062A = """\
episodes:
  - season: 2
    seasonal_number: 11
    absolute_number: 62
    segments:
      - { letter: A, title: "Les demoiselles cambrioleuses" }
"""
_HASH = "0123456789abcdef0123456789abcdef"
_RESULT = {
    "hash": _HASH,
    "name": "Keroro N°062A Les demoiselles cambrioleuses.avi",
    "size_bytes": 367_001_600,
    "sources": {"total": 3},
}
# A million recursion steps: tens of milliseconds at least, far below the console's budget.
_COUNTING_QUERY = (
    "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r WHERE x < 1000000)"
    " SELECT count(*) FROM r"
)
_CONSOLE_ELAPSED = re.compile(r"1 rows in (\d+) ms")
_WEBUI_SERVING = re.compile(r"^webui serving on (.+):(\d+) \(own thread\)$")
# Far beyond what the fake takes to see each step: only a broken assembly ever reaches it.
_WAIT_SECONDS = 10.0


def _config(tmp_path: Path, **sections: object) -> dict[str, Any]:
    """An observer's ``crawler.yml``, one ed2k keyword, ``sections`` replacing its own."""
    return {
        "shutdown_deadline_seconds": _WAIT_SECONDS,
        "search": {
            "keywords": ["keroro"],
            "backoff": {
                "base_seconds": 2.0,
                "cap_seconds": 60.0,
                "factor": 2.0,
                "jitter_ratio": 0.0,
            },
        },
        "amule_api_password": "${AMULE_API_PASSWORD}",
        "catalog_db_path": str(tmp_path / "catalog.db"),
        "local_db_path": str(tmp_path / "local.db"),
        "observability": {"log_level": "INFO"},
    } | sections


def _record_node_id(tmp_path: Path, *, node_id: NodeId) -> None:
    """``local.db`` holding ``node_id``, as a node started before."""
    with local_scope(tmp_path / "local.db") as local:
        SqliteNodeIdStore(local).record_node_id(node_id, created_at=SystemWallClock().now())


def _write(path: Path, *, config: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    return path


def _crawl(
    server: FakeAmuleApiServer,
    *,
    config_path: Path,
    targets_path: Path = _SHIPPED_TARGETS,
    root_logger: logging.Logger | None = None,
) -> asyncio.Task[None]:
    crawler_composition = CrawlerComposition(
        config_path=config_path,
        targets_path=targets_path,
        matcher_path=_MATCHER,
        webui_address=("127.0.0.1", 0),
        amule_api_address=(server.host, server.port),
        env={"AMULE_API_PASSWORD": PASSWORD},
        root_logger=root_logger or logging.Logger("root"),
    )
    return asyncio.create_task(crawler_composition.run())


def _webui_bound_address(messages: list[str]) -> tuple[str, int]:
    matches = [match for match in map(_WEBUI_SERVING.match, messages) if match is not None]
    assert len(matches) == 1, messages
    return matches[0].group(1), int(matches[0].group(2))


def _search_types(api: FakeAmuleApi) -> list[str]:
    """The type of every ``POST /search`` the fake saw, in order."""
    return [
        json.loads(request.content)["type"]
        for request in api.requests
        if request.method == "POST" and request.url.path == "/api/v1/search"
    ]


def _send_sigterm(default_handler: object) -> None:
    """Only once the run handles SIGTERM: a missing handler then fails instead of killing pytest."""
    assert signal.getsignal(signal.SIGTERM) is not default_handler
    signal.raise_signal(signal.SIGTERM)


class _SigtermAtRecord(logging.Handler):
    """Raises one SIGTERM on the thread that first logs ``message``, there and then, as one
    arriving in the middle of the step that logs it; only once the run handles SIGTERM."""

    def __init__(self, message: str, *, default_handler: object) -> None:
        super().__init__()
        self._message = message
        self._default_handler = default_handler
        self._sent = False

    def emit(self, record: logging.LogRecord) -> None:
        if not self._sent and record.getMessage() == self._message:
            self._sent = True
            _send_sigterm(self._default_handler)


def _searches_read(api: FakeAmuleApi) -> int:
    """How many searches had their result rows read, past the zero-row progress reads."""
    paths = {
        request.url.path
        for request in api.requests
        if request.url.path.endswith("/results") and request.url.params.get("limit") != "0"
    }
    return len(paths)


def _has_logged_out(api: FakeAmuleApi) -> bool:
    return any(request.url.path == "/api/v1/auth/logout" for request in api.requests)


async def _crawl_until_a_search_is_read(config_path: Path, *, targets_path: Path) -> None:
    default_sigterm = signal.getsignal(signal.SIGTERM)
    with FakeAmuleApiServer(FakeAmuleApi()) as server:
        run = _crawl(server, config_path=config_path, targets_path=targets_path)
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 1, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)


@pytest.mark.asyncio
async def test_full_mode_catalogues_queues_serves_the_webui_and_metrics_and_stops_on_restart(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    download = {
        "enabled": True,
        "poll_interval_seconds": 30.0,
        "min_free_bytes": 1,
        "lost_after_seconds": 86400,
        "output_dir": str(tmp_path),
        "reappeared_after_seconds": 43200,
        "sources_interval_seconds": 300,
    }
    _record_node_id(tmp_path, node_id=NodeId("wired-node"))
    config_path = _write(
        tmp_path / "crawler.yml",
        config=_config(tmp_path, observability={"log_level": "INFO"}, download=download),
    )
    targets_path = tmp_path / "targets.yml"
    targets_path.write_text(_TARGET_062A, encoding="utf-8")
    api = FakeAmuleApi(results=[_RESULT])

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path, targets_path=targets_path)
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: bool(seen.added_links), timeout_seconds=_WAIT_SECONDS
        )
        host, port = _webui_bound_address(caplog.messages)
        async with httpx.AsyncClient() as http:
            metrics = await http.get(f"http://{host}:{port}/metrics")
            catalog_query, local_query = [  # each table lives in one database only
                await http.post(f"http://{host}:{port}/console.csv", data=form)
                for form in (
                    {"sql": "SELECT native_id FROM files", "db": "catalog"},
                    {"sql": "SELECT native_id FROM downloads", "db": "local"},
                )
            ]
            dashboard, files, node = [
                await http.get(f"http://{host}:{port}{path}") for path in ("/", "/files", "/node")
            ]
            timed_query = await http.post(
                f"http://{host}:{port}/console", data={"sql": _COUNTING_QUERY, "db": "catalog"}
            )
            restart = await http.post(f"http://{host}:{port}/controls/restart")
        await asyncio.wait_for(run, _WAIT_SECONDS)

    named_messages = [(record.name, record.getMessage()) for record in caplog.records]
    assert (  # each logs under its module's name, which an operator's filters read
        "p2pwatch.composition.crawler_composition",
        f"p2pwatch version {version('p2pwatch')}",
    ) in named_messages
    assert any(
        name == "p2pwatch.application.steps.search_worker" and "decision(s) changed" in message
        for name, message in named_messages
    )
    assert (
        "p2pwatch.application.crawler_lifecycle",
        "crawler started: node_id=wired-node",
    ) in named_messages
    assert "Reevaluation: 0 files evaluated, 0 decisions changed" in caplog.messages
    assert (
        "p2pwatch.application.steps.download_decider",
        f"candidate file={_HASH} queued for download",
    ) in named_messages
    assert "🟢 node online (download on): alerts reset" in caplog.messages
    assert api.logins == 1  # one session per node: it searches, reads the status and downloads
    assert len(api.added_links) == 1 and _HASH in api.added_links[0].lower()
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        assert observation_node_ids(catalog) == {"wired-node"}
        assert decision_node_ids(catalog) == {"wired-node"}
    assert (host, port != 8080) == ("127.0.0.1", True)
    assert metrics.status_code == 200
    assert metrics.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
    assert "p2pwatch_crawler_up" not in metrics.text  # set to 1 and never to 0, it told nothing
    assert "p2pwatch_observations_total{" in metrics.text
    assert (catalog_query.status_code, local_query.status_code) == (200, 200)
    assert _HASH in catalog_query.text and _HASH in local_query.text
    assert '<a href="/targets/062A">062A</a>' in dashboard.text  # catalog.db's coverage
    assert f"<dd>{api.version['daemon_version']}</dd>" in dashboard.text  # the status reading store
    assert 'title="Keroro N°062A Les demoiselles cambrioleuses.avi"' in files.text
    assert f"<td>{_HASH}</td>" in node.text  # local.db's tracked download
    elapsed = _CONSOLE_ELAPSED.search(timed_query.text)
    assert elapsed is not None and int(elapsed.group(1)) > 0  # timed on the app's monotonic clock
    assert restart.status_code == 303
    assert not any(thread.name == "webui" for thread in threading.enumerate())
    with warnings.catch_warnings(record=True) as caught:  # the webui's readers left unclosed
        warnings.simplefilter("always")
        gc.collect()
    assert [str(warning.message) for warning in caught] == []


def _has_read_the_sources_twice(api: FakeAmuleApi) -> bool:
    """Source tracking's second read: its iterations run one after the other, so the first has
    written what it read."""
    paths = [request.url.path for request in api.requests]
    return paths.count(f"/api/v1/downloads/{_HASH}/clients") >= 2


@pytest.mark.asyncio
async def test_download_tracking_records_a_tracked_downloads_sources_under_the_nodes_id(
    tmp_path: Path,
) -> None:
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        insert_file(catalog, native_id=_HASH)
    with local_scope(tmp_path / "local.db") as local:
        SqliteTrackedDownloadStore(local).record_queued(
            FileKey(network=Network.ED2K, native_id=_HASH),
            target_id=TargetId("062A"),
            queued_at=SystemWallClock().now(),
        )
    download = {
        "enabled": True,
        "poll_interval_seconds": 0.05,
        "min_free_bytes": 1,
        "lost_after_seconds": 86400,
        "output_dir": str(tmp_path),
        "reappeared_after_seconds": 43200,
        "sources_interval_seconds": 0.05,
    }
    _record_node_id(tmp_path, node_id=NodeId("wired-node"))
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path, download=download))
    listed = {"hash": _HASH, "size_bytes": 10, "completed_bytes": 4, "status": "downloading"}
    source = {"ecid": 1, "name": "peer", "user_hash": "1f" * 16, "role": "downloading_from"}
    api = FakeAmuleApi(downloads=[listed], clients={_HASH: [source]})
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server:
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for, _has_read_the_sources_twice, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    with catalog_scope(tmp_path / "catalog.db") as catalog:
        assert source_variant_node_ids(catalog) == {"wired-node"}


def _woken_downloads_config(tmp_path: Path) -> tuple[Path, Path]:
    """``crawler.yml`` and ``targets.yml`` of a node whose download rounds after its first start
    on a wake alone, their poll interval past the waits below."""
    download = {
        "enabled": True,
        "poll_interval_seconds": 3 * _WAIT_SECONDS,
        "min_free_bytes": 1,
        "lost_after_seconds": 86400,
        "output_dir": str(tmp_path),
        "reappeared_after_seconds": 43200,
        "sources_interval_seconds": 300,
    }
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path, download=download))
    targets_path = tmp_path / "targets.yml"
    targets_path.write_text(_TARGET_062A, encoding="utf-8")
    return config_path, targets_path


def _has_listed_the_downloads(api: FakeAmuleApi) -> bool:
    """A round's listing, after its actions: a retry from then on waits for the next round."""
    return "/api/v1/downloads" in [request.url.path for request in api.requests]


@pytest.mark.asyncio
async def test_a_retry_on_the_node_page_wakes_the_tracking_which_starts_the_file_again(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    file = FileKey(network=Network.ED2K, native_id=_HASH)
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        insert_file(catalog, native_id=_HASH)
        insert_observation(catalog, native_id=_HASH, filename=str(_RESULT["name"]))
        insert_decision(catalog, native_id=_HASH, target_id="062A", tier="download")
    with local_scope(tmp_path / "local.db") as local:
        store = SqliteTrackedDownloadStore(local)
        store.record_queued(file, target_id=TargetId("062A"), queued_at=SystemWallClock().now())
        store.set_state(file, state=DownloadState.FAILED, failure_reason=FailureReason.REJECTED)
    config_path, targets_path = _woken_downloads_config(tmp_path)
    api = FakeAmuleApi()
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path, targets_path=targets_path)
        assert await asyncio.to_thread(
            server.wait_for, _has_listed_the_downloads, timeout_seconds=_WAIT_SECONDS
        )
        host, port = _webui_bound_address(caplog.messages)
        async with httpx.AsyncClient() as http:
            retry = await http.post(
                f"http://{host}:{port}/controls/downloads/{file.file_id.hex()}/retry"
            )
        started = await asyncio.to_thread(
            server.wait_for, lambda seen: bool(seen.added_links), timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert (retry.status_code, started) == (303, True)
    assert _HASH in api.added_links[0].lower()
    assert (
        "p2pwatch.application.steps.download_action_applier",
        f"retry of file={_HASH}: its download failed as rejected is no longer tracked, the file"
        " is decided again",
    ) in [(record.name, record.getMessage()) for record in caplog.records]


@pytest.mark.asyncio
async def test_an_abandon_on_the_node_page_wakes_the_tracking_which_cancels_the_file(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    file = FileKey(network=Network.ED2K, native_id=_HASH)
    with local_scope(tmp_path / "local.db") as local:
        store = SqliteTrackedDownloadStore(local)
        store.record_queued(file, target_id=TargetId("062A"), queued_at=SystemWallClock().now())
        store.set_state(file, state=DownloadState.DOWNLOADING)
    config_path, targets_path = _woken_downloads_config(tmp_path)
    api = FakeAmuleApi(downloads=[{"hash": _HASH, "status": "downloading", "size_bytes": 10}])
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path, targets_path=targets_path)
        assert await asyncio.to_thread(
            server.wait_for, _has_listed_the_downloads, timeout_seconds=_WAIT_SECONDS
        )
        host, port = _webui_bound_address(caplog.messages)
        async with httpx.AsyncClient() as http:
            abandon = await http.post(
                f"http://{host}:{port}/controls/downloads/{file.file_id.hex()}/abandon"
            )
        cancelled = await asyncio.to_thread(
            server.wait_for, lambda seen: not seen.downloads, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert (abandon.status_code, cancelled) == (303, True)
    assert (
        "p2pwatch.application.steps.download_action_applier",
        f"file={_HASH} abandoned: cancelled in the client",
    ) in [(record.name, record.getMessage()) for record in caplog.records]


def _download_tracking_has_listed_twice(api: FakeAmuleApi) -> bool:
    """A second cycle's listing, so the first has read the free space; source tracking lists once
    beside them, then waits its 300 s."""
    return [request.url.path for request in api.requests].count("/api/v1/downloads") >= 3


@pytest.mark.asyncio
async def test_a_disk_under_its_floor_alerts_with_the_floor_from_the_config(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    download = {
        "enabled": True,
        "poll_interval_seconds": 0.05,
        "min_free_bytes": 2**60,  # beyond any disk: every reading is under it
        "output_dir": str(tmp_path),
    }
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path, download=download))
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(FakeAmuleApi()) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for, _download_tracking_has_listed_twice, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert "download disk amuled, disk space low: healthy to failing" in caplog.messages
    low = "amuled download disk low: under the 1073741824.0 GiB floor: impact: no new download"
    assert caplog.messages.count(low) == 1


@pytest.mark.asyncio
async def test_each_job_is_handed_the_time_limit_its_path_bounds(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    download = {
        "enabled": True,
        "poll_interval_seconds": 0.05,
        "min_free_bytes": 1,
        "output_dir": str(tmp_path),
    }
    config = _config(
        tmp_path,
        search=_config(tmp_path)["search"] | {"keywords": ["keroro", "keroro mission"]},
        observability={"log_level": "DEBUG"},
        download=download,
    )
    config_path = _write(tmp_path / "crawler.yml", config=config)

    with caplog.at_level(logging.DEBUG):
        await _crawl_until_a_search_is_read(config_path, targets_path=_SHIPPED_TARGETS)

    # One call to amuled: its requests of 60 s each; each limit then adds its 300 s of margin. The
    # status reading, download and source tracking: two calls, their notifications left awaiting
    # nothing. An eD2k search: the other keyword's search ahead (its budget, then two calls), the
    # spacing, its budget and three calls. A Kad search: a spacing for each keyword on its Kad
    # word, two budgets and four calls. The stall watch awaits nothing: the margin alone. The
    # webui's thread watch, first of the supervisor's list: a relaunch's join and start, 5 s each.
    call, margin = REQUESTS_PER_CALL * 60, 300
    two_calls = 2 * call + margin
    ed2k = (120 + 2 * call) + 60 + 120 + 3 * call + margin
    kad = 2 * 60 + 2 * 120 + 4 * call + margin
    assert [message for message in caplog.messages if ": time limit " in message] == [
        "webui thread watch: time limit 310 s",
        f"status reading amuled: time limit {two_calls} s",
        f"download tracking amuled: time limit {two_calls} s",
        f"source tracking amuled: time limit {two_calls} s",
        f"search 'keroro' amuled ed2k: time limit {ed2k} s",
        f"search 'keroro mission' amuled ed2k: time limit {ed2k} s",
        f"search 'keroro' amuled kad: time limit {kad} s",
        f"search 'keroro mission' amuled kad: time limit {kad} s",
        "stall watch amuled: time limit 300 s",
    ]


@pytest.mark.asyncio
async def test_every_job_the_node_builds_has_a_name_of_its_own(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sink = ThreadingHTTPServer(("127.0.0.1", 0), FakeNotificationSink)
    FakeNotificationSink.received = []
    threading.Thread(target=sink.serve_forever, daemon=True).start()
    # Two destinations alike, two keywords on each channel: a job's alert is keyed by its name.
    notification = {"url": f"json://127.0.0.1:{sink.server_port}/", "audience": "operations"}
    download = {"enabled": True, "poll_interval_seconds": 0.05, "output_dir": str(tmp_path)}
    config = _config(
        tmp_path,
        search=_config(tmp_path)["search"] | {"keywords": ["keroro", "titar"]},
        observability={"log_level": "DEBUG", "notifications": [notification, notification]},
        download=download,
    )
    config_path = _write(tmp_path / "crawler.yml", config=config)

    with caplog.at_level(logging.DEBUG):
        await _crawl_until_a_search_is_read(config_path, targets_path=_SHIPPED_TARGETS)
    sink.shutdown()
    sink.server_close()

    names = [
        message.split(": time limit ")[0]
        for message in caplog.messages
        if ": time limit " in message
    ]
    # The status reading, the downloads' two, 4 searches, the two watches, a sending per
    # destination.
    assert len(names) == 11
    assert len(set(names)) == len(names), names


@pytest.mark.asyncio
async def test_a_reading_of_both_channels_connected_and_connectable_records_every_rule(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # A rule its dependency lacks raises at its first record: a bug of the status reading, logged.
    status = {
        "ec_connected": True,
        "ed2k": {"state": "connected", "high_id": True},
        "kad": {"state": "connected", "firewalled_tcp": False},
    }
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    dispatcher_logger = logging.getLogger(ObservabilityEventDispatcher.__module__)
    # Its handler runs on the loop, so the reading's records end before the stop is seen.
    sigterm = _SigtermAtRecord(
        "status amuled kad: connected yes, connectable yes",
        default_handler=signal.getsignal(signal.SIGTERM),
    )
    dispatcher_logger.addHandler(sigterm)
    try:
        with (
            FakeAmuleApiServer(FakeAmuleApi(status=status)) as server,
            caplog.at_level(logging.DEBUG),
        ):
            await asyncio.wait_for(_crawl(server, config_path=config_path), _WAIT_SECONDS)
    finally:
        dispatcher_logger.removeHandler(sigterm)

    assert "status amuled ed2k: connected yes, connectable yes" in caplog.messages
    assert [message for message in caplog.messages if message.startswith("bug in ")] == []


@pytest.mark.asyncio
async def test_the_nodes_notifications_carry_its_id_in_their_username_and_title(
    tmp_path: Path,
) -> None:
    sink = ThreadingHTTPServer(("127.0.0.1", 0), FakeNotificationSink)
    FakeNotificationSink.received = []
    threading.Thread(target=sink.serve_forever, daemon=True).start()
    notification = {"url": f"json://127.0.0.1:{sink.server_port}/", "audience": "operations"}
    observability = {"log_level": "INFO", "notifications": [notification]}
    _record_node_id(tmp_path, node_id=NodeId("wired-node"))
    config_path = _write(
        tmp_path / "crawler.yml", config=_config(tmp_path, observability=observability)
    )
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(FakeAmuleApi()) as server:
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 1, timeout_seconds=_WAIT_SECONDS
        )
        # The node online, sent by the notifier's job while it runs, before any stop.
        sent_running = await asyncio.to_thread(
            FakeNotificationSink.wait_for,
            ("p2pwatch - wired-node", "[wired-node]"),
            timeout_seconds=_WAIT_SECONDS,
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)
    sink.shutdown()
    sink.server_close()

    assert sent_running


@pytest.mark.asyncio
async def test_a_notification_a_stop_left_unsent_is_lost_once_the_node_starts_again(
    tmp_path: Path,
) -> None:
    sink = ThreadingHTTPServer(("127.0.0.1", 0), FakeNotificationSink)
    FakeNotificationSink.received = []
    threading.Thread(target=sink.serve_forever, daemon=True).start()
    notification = {"url": f"json://127.0.0.1:{sink.server_port}/", "audience": "operations"}
    observability = {"log_level": "INFO", "notifications": [notification]}
    left_unsent = {
        "message": "amuled unreachable for 2 min",
        "detail": None,
        "severity": "WARNING",
        "node_id": "an-earlier-run",
    }
    # Left by a node of local.db's version 18, the last to keep its outbox there.
    with local_scope_at(tmp_path / "local.db", version=18) as local:
        local.execute(
            "INSERT INTO pending_notifications"
            " VALUES (1, 'json', 'operations', 1, 'relayed_log_line', ?)",
            (json.dumps(left_unsent),),
        )
    config_path = _write(
        tmp_path / "crawler.yml", config=_config(tmp_path, observability=observability)
    )
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(FakeAmuleApi()) as server:
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 1, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)
    sink.shutdown()
    sink.server_close()

    # The run's own notifications went out, the earlier run's never.
    assert FakeNotificationSink.received
    assert ("p2pwatch - an-earlier-run", "[an-earlier-run]") not in FakeNotificationSink.received


@pytest.mark.asyncio
async def test_a_node_whose_password_amuled_refuses_runs_alerts_and_logs_in_once(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    api = FakeAmuleApi(password="another")
    alert = "amuled refuses the password: check the configuration: impact: no search, no download"
    dispatcher_logger = logging.getLogger(ObservabilityEventDispatcher.__module__)
    sigterm = _SigtermAtRecord(alert, default_handler=signal.getsignal(signal.SIGTERM))
    dispatcher_logger.addHandler(sigterm)
    try:
        with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
            # Returns at the SIGTERM, with no exception: the node ran.
            await asyncio.wait_for(_crawl(server, config_path=config_path), _WAIT_SECONDS)
    finally:
        dispatcher_logger.removeHandler(sigterm)

    assert alert in caplog.messages
    # Every job called amuled meanwhile, each refused at once: the next login waits a minute.
    assert [request.url.path for request in api.requests] == ["/api/v1/auth/login"]
    with local_scope(tmp_path / "local.db") as local:
        assert SqliteNodeIdStore(local).read_node_id() is not None


@pytest.mark.asyncio
async def test_a_status_interval_of_50_ms_alerts_amuled_unreachable_for_a_tenth_of_a_second(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config = _config(tmp_path, health={"client_status_interval_seconds": 0.05})
    config_path = _write(tmp_path / "crawler.yml", config=config)
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _request: error(
        503, code="daemon_unreachable"
    )
    alert = "amuled unreachable for 0.1 s: impact: no search, no download"
    dispatcher_logger = logging.getLogger(ObservabilityEventDispatcher.__module__)
    sigterm = _SigtermAtRecord(alert, default_handler=signal.getsignal(signal.SIGTERM))
    dispatcher_logger.addHandler(sigterm)
    try:
        with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
            # Returns at the SIGTERM the alert raises, the third reading 0.1 s after the first.
            await asyncio.wait_for(_crawl(server, config_path=config_path), _WAIT_SECONDS)
    finally:
        dispatcher_logger.removeHandler(sigterm)

    assert alert in caplog.messages


def _requests_to(api: FakeAmuleApi, /, *, path: str) -> int:
    return sum(request.url.path == path for request in api.requests)


@pytest.mark.asyncio
async def test_the_dashboard_reads_a_reading_older_than_two_status_intervals_out_of_date(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    interval_seconds = 0.05
    config = _config(tmp_path, health={"client_status_interval_seconds": interval_seconds})
    config_path = _write(tmp_path / "crawler.yml", config=config)
    api = FakeAmuleApi()
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for,
            lambda seen: _requests_to(seen, path="/api/v1/version") >= 1,
            timeout_seconds=_WAIT_SECONDS,
        )
        # amuled's password changed: from the next reading on, none is published.
        api.password = "changed"
        api.overrides[("GET", "/api/v1/status")] = lambda _request: error(401, code="expired")
        assert await asyncio.to_thread(
            server.wait_for,
            lambda seen: _requests_to(seen, path="/api/v1/auth/login") >= 2,
            timeout_seconds=_WAIT_SECONDS,
        )
        await asyncio.sleep(4 * interval_seconds)  # noqa: TID251
        host, port = _webui_bound_address(caplog.messages)
        async with httpx.AsyncClient() as http:
            dashboard = await http.get(f"http://{host}:{port}/")
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    [reading] = re.findall(r"<dt>Last reading</dt><dd>(.*?)</dd>", dashboard.text)
    assert reading.startswith("Out of date: last reading at "), reading


@pytest.mark.asyncio
async def test_a_node_starting_while_amuled_is_down_tries_its_login_before_it_starts(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _record_node_id(tmp_path, node_id=NodeId("wired-node"))
    config = _config(tmp_path, health={"client_status_interval_seconds": 0.05})
    config_path = _write(tmp_path / "crawler.yml", config=config)
    api = FakeAmuleApi()
    api.overrides[("POST", "/api/v1/auth/login")] = lambda _request: error(
        503, code="daemon_unreachable"
    )
    alert = "amuled unreachable for 0.1 s: impact: no search, no download"
    dispatcher_logger = logging.getLogger(ObservabilityEventDispatcher.__module__)
    # Stopped once the first iterations have ended: one cut at its connect would leave its socket
    # open.
    sigterm = _SigtermAtRecord(alert, default_handler=signal.getsignal(signal.SIGTERM))
    dispatcher_logger.addHandler(sigterm)
    try:
        with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
            await asyncio.wait_for(_crawl(server, config_path=config_path), _WAIT_SECONDS)
    finally:
        dispatcher_logger.removeHandler(sigterm)

    started = caplog.messages.index("crawler started: node_id=wired-node")
    assert [message for message in caplog.messages[:started] if "amuled" in message] == [
        "amuled unreachable at startup (POST /api/v1/auth/login: 503 daemon_unreachable: nope):"
        " tolerated, the jobs retry"
    ]


@pytest.mark.asyncio
async def test_a_node_logs_in_to_amuled_once_then_out_at_its_stop(tmp_path: Path) -> None:
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    api = FakeAmuleApi()
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server:
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 1, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert (api.logins, api.logouts) == (1, 1)


@pytest.mark.asyncio
async def test_observer_mode_crawls_its_config_files_with_one_ed2k_search_until_a_sigterm(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # Both keywords' ed2k searches share one client, which spaces their starts by a minute: two
    # clients would start both at once and break the network's pacing.
    config_path = _write(
        tmp_path / "crawler.yml",
        config=_config(
            tmp_path,
            search=_config(tmp_path)["search"] | {"keywords": ["keroro", "titar"]},
            observability={"log_level": "DEBUG"},
        ),
    )
    api = FakeAmuleApi()
    default_sigterm = signal.getsignal(signal.SIGTERM)
    root_logger = logging.Logger("root")

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path, root_logger=root_logger)
        # The first ed2k search and both Kad ones, each read to its end.
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 3, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert _search_types(api).count("global") == 1
    assert root_logger.level == logging.DEBUG
    assert "🟢 node online (download off): alerts reset" in caplog.messages
    assert api.logins == 1
    assert _webui_bound_address(caplog.messages)[0] == "127.0.0.1"  # served in crawl-only too


@dataclass(frozen=True, kw_only=True)
class _StalledLogout:
    """Holds the logout until ``released``, then answers it."""

    released: threading.Event

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.released.wait(_WAIT_SECONDS)
        return httpx.Response(204)


async def _stop_during_the_logout(
    api: FakeAmuleApi,
    *,
    config_path: Path,
    deadline_seconds: float,
    released: threading.Event,
    default_sigterm: object,
) -> tuple[bool, bool, float]:
    loop = asyncio.get_running_loop()
    with FakeAmuleApiServer(api) as server:
        run = _crawl(server, config_path=config_path)
        assert await asyncio.to_thread(
            server.wait_for,
            lambda seen: _searches_read(seen) >= 1,
            timeout_seconds=_WAIT_SECONDS,
        )
        # Only time shows an absence: armed from the start, the deadline would end the run.
        await asyncio.sleep(2 * deadline_seconds)  # noqa: TID251
        logged_out_before_the_stop = _has_logged_out(api)
        _send_sigterm(default_sigterm)
        stopped_at = loop.time()
        await asyncio.wait({run}, timeout=2 * _WAIT_SECONDS)
        elapsed = loop.time() - stopped_at
        released.set()
    return (
        logged_out_before_the_stop,
        isinstance(run.exception(), ShutdownDeadlineError),
        elapsed,
    )


# The cut close may leave the client's sockets open, as the process exit closes them in production.
@pytest.mark.filterwarnings("ignore:unclosed:ResourceWarning")
def test_the_shutdown_deadline_spares_the_run_then_cuts_a_logout_amuled_never_answers(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    deadline_seconds = 0.2
    config_path = _write(
        tmp_path / "crawler.yml",
        config=_config(tmp_path, shutdown_deadline_seconds=deadline_seconds),
    )
    api = FakeAmuleApi()
    released = threading.Event()
    api.overrides[("POST", "/api/v1/auth/logout")] = _StalledLogout(released=released)
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with caplog.at_level(logging.INFO):
        logged_out_before_the_stop, timed_out, elapsed = asyncio.run(
            _stop_during_the_logout(
                api,
                config_path=config_path,
                deadline_seconds=deadline_seconds,
                released=released,
                default_sigterm=default_sigterm,
            )
        )
        gc.collect()  # collected here, where the leak is tolerated, not in a later test

    assert not logged_out_before_the_stop
    # Unbounded, the close would wait out the client's own 10 s timeout, then return.
    assert timed_out
    assert elapsed < _WAIT_SECONDS / 2


@pytest.mark.asyncio
async def test_a_backoff_the_previous_run_saved_holds_the_ed2k_search(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with local_scope(tmp_path / "local.db") as local:
        SqliteBackoffStateStore(local).set_backoff_states(
            {
                BackoffKey(client_name=ClientName("amuled"), channel=Channel("ed2k")): BackoffState(
                    attempts=1, started_at=SystemWallClock().now(), delay=timedelta(hours=1)
                )
            }
        )
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    api = FakeAmuleApi()
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path)
        # Unheld, the ed2k start goes out with Kad's, well before Kad's search is read to its end.
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 1, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert _search_types(api) == ["kad"]


@pytest.mark.asyncio
async def test_a_search_start_the_previous_run_wrote_holds_the_ed2k_search_and_kad_s_is_written(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with local_scope(tmp_path / "local.db") as local:
        SqliteSearchStartStore(local).set_latest_start(
            ClientName("amuled"),
            start=LatestSearchStart(
                channel=Channel("ed2k"), scope="", started_at=SystemWallClock().now()
            ),
        )
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    api = FakeAmuleApi()
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
        run = _crawl(server, config_path=config_path)
        # Unheld, the ed2k start goes out with Kad's, well before Kad's search is read to its end.
        assert await asyncio.to_thread(
            server.wait_for, lambda seen: _searches_read(seen) >= 1, timeout_seconds=_WAIT_SECONDS
        )
        _send_sigterm(default_sigterm)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    assert _search_types(api) == ["kad"]
    with local_scope(tmp_path / "local.db") as local:
        starts = SqliteSearchStartStore(local).read_latest_starts(ClientName("amuled"))
    assert sorted((start.channel, start.scope) for start in starts) == [
        ("ed2k", ""),
        ("kad", "keroro"),
    ]


def _forget_the_search_starts(tmp_path: Path) -> None:
    """Each run must read a search within 10 s, where a start the run before wrote holds 60 s."""
    with local_scope(tmp_path / "local.db") as local:
        local.execute("DELETE FROM latest_search_starts")


@pytest.mark.asyncio
async def test_a_restart_on_the_same_policy_re_evaluates_the_catalogue_again(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    targets_path = tmp_path / "targets.yml"
    targets_path.write_text(_TARGET_062A, encoding="utf-8")

    with caplog.at_level(logging.INFO):
        await _crawl_until_a_search_is_read(config_path, targets_path=targets_path)
        _forget_the_search_starts(tmp_path)
        await _crawl_until_a_search_is_read(config_path, targets_path=targets_path)

    reevaluations = [message for message in caplog.messages if message.startswith("Reevaluation")]
    assert reevaluations == [
        "Reevaluation: 0 files evaluated, 0 decisions changed",
        "Reevaluation: 0 files evaluated, 0 decisions changed",
    ]


@pytest.mark.asyncio
async def test_a_re_evaluation_logs_its_progress_under_its_module_s_name(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        for index in range(200):  # the composition's progress interval
            native_id = f"{index:032x}"
            insert_file(catalog, native_id=native_id)
            insert_observation(catalog, native_id=native_id, filename=f"unrelated_{index}.avi")
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    targets_path = tmp_path / "targets.yml"
    targets_path.write_text(_TARGET_062A, encoding="utf-8")

    with caplog.at_level(logging.INFO):
        await _crawl_until_a_search_is_read(config_path, targets_path=targets_path)

    assert (
        "p2pwatch.application.steps.catalog_reevaluator",
        "reevaluation: 200/200 files, 0 rows written",
    ) in [(record.name, record.getMessage()) for record in caplog.records]


_STOPPED_PASS = re.compile(
    r"^reevaluation stopped by the shutdown at (\d+)/400 files: the pass runs again at"
    r" the next start$"
)


@pytest.mark.asyncio
async def test_a_sigterm_during_a_re_evaluation_stops_its_pass_and_the_run_at_once(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with catalog_scope(tmp_path / "catalog.db") as catalog:
        for index in range(400):  # twice the composition's progress interval
            native_id = f"{index:032x}"
            insert_file(catalog, native_id=native_id)
            insert_observation(catalog, native_id=native_id, filename=f"unrelated_{index}.avi")
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    # One target: the shipped ones cost about 45 ms a file under coverage.
    targets_path = tmp_path / "targets.yml"
    targets_path.write_text(_TARGET_062A, encoding="utf-8")
    reevaluator_logger = logging.getLogger(CatalogReevaluator.__module__)
    sigterm = _SigtermAtRecord(
        "reevaluation: 200/400 files, 0 rows written",
        default_handler=signal.getsignal(signal.SIGTERM),
    )
    reevaluator_logger.addHandler(sigterm)
    try:
        with FakeAmuleApiServer(FakeAmuleApi()) as server, caplog.at_level(logging.INFO):
            await asyncio.wait_for(
                _crawl(server, config_path=config_path, targets_path=targets_path), _WAIT_SECONDS
            )
    finally:
        reevaluator_logger.removeHandler(sigterm)

    [stopped] = [match for match in map(_STOPPED_PASS.match, caplog.messages) if match]
    assert 200 <= int(stopped.group(1)) < 400


# A table that 0008 copies: a statement long enough for the shutdown check to run inside it.
_FILES_AT_5 = (
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 5000)"
    " INSERT INTO files (ed2k_hash, size_bytes) SELECT printf('%032x', i), 1 FROM n"
)
_INTERRUPTED_START = re.compile(
    r"^Shutdown requested during the start: the migrations of (.+) rolled back at migration"
    r" \d+, the database left at version 5; exiting\.$",
    re.MULTILINE,
)


@pytest.mark.asyncio
async def test_a_sigterm_during_the_migrations_rolls_their_block_back_and_ends_the_start(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    catalog_path = tmp_path / "catalog.db"
    with catalog_scope_at(catalog_path, version=5) as catalog:
        catalog.execute(_FILES_AT_5)
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    api = FakeAmuleApi()
    connector_logger = logging.getLogger(SqliteDatabaseConnector.__module__)
    sigterm = _SigtermAtRecord(
        "migration 6: applying", default_handler=signal.getsignal(signal.SIGTERM)
    )
    connector_logger.addHandler(sigterm)
    try:
        with FakeAmuleApiServer(api) as server, caplog.at_level(logging.INFO):
            await asyncio.wait_for(_crawl(server, config_path=config_path), _WAIT_SECONDS)
    finally:
        connector_logger.removeHandler(sigterm)

    interrupted = _INTERRUPTED_START.search(capsys.readouterr().err)
    assert interrupted is not None and interrupted.group(1) == str(catalog_path)
    with reader_scope(catalog_path) as catalog:
        assert rows(catalog, sql="PRAGMA user_version") == [{"user_version": 5}]
    assert not (tmp_path / "local.db").exists()
    assert api.logins == 0


@pytest.mark.asyncio
async def test_a_version_5_catalog_is_copied_before_its_migrations(tmp_path: Path) -> None:
    with catalog_scope_at(tmp_path / "catalog.db", version=5):
        pass
    config_path = _write(tmp_path / "crawler.yml", config=_config(tmp_path))
    before = datetime.now(UTC).replace(microsecond=0)  # noqa: TID251

    await _crawl_until_a_search_is_read(config_path, targets_path=_SHIPPED_TARGETS)

    after = datetime.now(UTC)  # noqa: TID251
    [(prefix, instant)] = pre_migration_copies(tmp_path)
    assert prefix == "catalog.db.pre-0006"
    assert before <= instant <= after
