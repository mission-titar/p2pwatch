"""The process's composer: what lives from the node's start to its exit, each piece built once,
whichever thread reads it first, and the crawl's composer it builds on the run's resources."""

import asyncio
import faulthandler
import os
import signal
import socket
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from starlette.applications import Starlette

from p2pwatch.adapters.driven.faulthandler_exit_timer import FaulthandlerExitTimer
from p2pwatch.adapters.driven.persistence_sqlite.errors import OpeningInterruptedError
from p2pwatch.adapters.driven.persistence_sqlite.migration_scripts import Migration
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    MigratedReadWriteConnectionScope,
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_id_store import SqliteNodeIdStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    SqlitePreMigrationCopier,
)
from p2pwatch.composition.locked_cached_property import LockedCachedProperty
from p2pwatch.composition.process_composer import LAST_RESORT_MARGIN_SECONDS, ProcessComposer
from p2pwatch.domain.crawler_config import LoadedConfig, NotificationDestinationConfig
from p2pwatch.domain.download.action import DownloadAction, DownloadActionKind
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.matching.models import FileCandidate
from p2pwatch.domain.observability.node_metric import GaugeSetting, NodeGauge
from p2pwatch.domain.observability.notification_destination import Audience, NotificationDestination
from p2pwatch.domain.store_error import StoreError
from tests.fakes.adapters.driven.fake_free_space_meter import FakeFreeSpaceMeter
from tests.fakes.adapters.driven.fake_memory_releaser import FakeMemoryReleaser
from tests.fakes.adapters.driven.fake_ticker import FakeTicker
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.fake_amule_api import PASSWORD, FakeAmuleApi
from tests.fakes.fake_amule_api_server import FakeAmuleApiServer
from tests.support.adapters.driven.persistence_sqlite.older_catalog import catalog_scope_at
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    local_scope,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    pre_migration_copies,
)
from tests.support.catalog_rows import insert_decision, insert_file, insert_observation
from tests.support.composition.crawl_composer import loaded_config
from tests.support.domain.health_alerts import UNREACHABLE

_DEADLINE_SECONDS = 10.0
_OPERATIONS = NotificationDestinationConfig(
    url="json://127.0.0.1:9/", audience=Audience.OPERATIONS, node_prefix=True
)
_HASH = "a" * 32
# Far beyond what a step takes here: only a piece built twice reaches it.
_WAIT_SECONDS = 2.0


def _config(tmp_path: Path) -> LoadedConfig:
    """The node's config files: its databases in ``tmp_path``, one operations destination."""
    loaded = loaded_config(keywords=["keroro"])
    crawler_config = loaded.crawler_config
    return replace(
        loaded,
        crawler_config=replace(
            crawler_config,
            shutdown_deadline_seconds=_DEADLINE_SECONDS,
            amule_api_password=PASSWORD,
            catalog_db_path=str(tmp_path / "catalog.db"),
            local_db_path=str(tmp_path / "local.db"),
            observability=replace(crawler_config.observability, notifications=(_OPERATIONS,)),
        ),
    )


class _ReadingOnlyConnector(SqliteDatabaseConnector):
    """A connector whose read-write openings raise: whatever opens through it reads alone."""

    def catalog(self, path: Path, *, exclusive: bool = False) -> MigratedReadWriteConnectionScope:
        raise AssertionError(f"{path.name} opened read-write")

    def local(self, path: Path) -> MigratedReadWriteConnectionScope:
        raise AssertionError(f"{path.name} opened read-write")

    def database(
        self, path: Path, *, scripts: tuple[Migration, ...], exclusive: bool = False
    ) -> MigratedReadWriteConnectionScope:
        raise AssertionError(f"{path.name} opened read-write")


class _ReadingOnlyProcessComposer(ProcessComposer):
    """The process's composer on a ``_ReadingOnlyConnector``."""

    @LockedCachedProperty
    def connector(self) -> SqliteDatabaseConnector:
        free_space_meter = FakeFreeSpaceMeter(1 << 62)
        return _ReadingOnlyConnector(
            SqlitePreMigrationCopier(
                FakeTime().wall,
                ticker=FakeTicker(),
                free_space_meter=free_space_meter,
                link=os.link,
            ),
            ticker=FakeTicker(),
            free_space_meter=free_space_meter,
            memory_releaser=FakeMemoryReleaser(),
            shutdown_request_reader=self.shutdown_request_store,
        )


class _RecordingDumpTracebackLater:
    """``faulthandler.dump_traceback_later`` in name: each timer it is asked for, kept."""

    def __init__(self) -> None:
        self.timers: list[tuple[float, bool]] = []

    def __call__(self, timeout: float, *, exit: bool, file: int) -> None:
        self.timers.append((timeout, exit))


class _RecordedExitProcessComposer(ProcessComposer):
    """The process's composer, its exit timer set on ``dump_traceback_later``."""

    def __init__(
        self, config: LoadedConfig, *, dump_traceback_later: _RecordingDumpTracebackLater
    ) -> None:
        super().__init__(
            config,
            webui_address=("127.0.0.1", 0),
            amule_api_address=("127.0.0.1", 9),
            amule_api_timeout_seconds=_WAIT_SECONDS,
        )
        self._dump_traceback_later = dump_traceback_later

    @LockedCachedProperty
    def exit_timer(self) -> FaulthandlerExitTimer:
        return FaulthandlerExitTimer(
            dump_traceback_later=self._dump_traceback_later,
            cancel_dump_traceback_later=faulthandler.cancel_dump_traceback_later,
            monotonic_clock=self.monotonic_clock,
            timeout=timedelta(minutes=5),
            beat=timedelta(seconds=10),
        )


def _composer(
    tmp_path: Path,
    *,
    amule_api_address: tuple[str, int] = ("127.0.0.1", 9),
    webui_address: tuple[str, int] = ("127.0.0.1", 0),
) -> ProcessComposer:
    return ProcessComposer(
        _config(tmp_path),
        webui_address=webui_address,
        amule_api_address=amule_api_address,
        amule_api_timeout_seconds=_WAIT_SECONDS,
    )


@pytest.fixture
def catalog_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with catalog_scope(tmp_path / "catalog.db") as connection:
        yield connection


@pytest.fixture
def local_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with local_scope(tmp_path / "local.db") as connection:
        yield connection


def _request_the_shutdown(composer: ProcessComposer) -> None:
    """As a signal's handler or the webui's thread does, reading the service first."""
    composer.request_shutdown_service.request_shutdown()


@pytest.mark.asyncio
async def test_the_last_resort_is_set_its_margin_past_the_shutdown_deadline(
    tmp_path: Path,
) -> None:
    composer = _composer(tmp_path)

    delay = composer.last_resort_delay

    assert delay == timedelta(seconds=_DEADLINE_SECONDS + LAST_RESORT_MARGIN_SECONDS)


@pytest.mark.asyncio
async def test_a_shutdown_requested_on_another_thread_wakes_the_run_s_wait(tmp_path: Path) -> None:
    composer = _composer(tmp_path)
    waiting = asyncio.create_task(composer.shutdown_request_store.wait_until_shutdown_requested())
    await asyncio.sleep(0)  # noqa: TID251  # the wait begins

    await asyncio.to_thread(_request_the_shutdown, composer)

    await asyncio.wait_for(waiting, _WAIT_SECONDS)


@pytest.mark.asyncio
async def test_a_sigterm_to_the_entered_process_interrupts_an_opening_of_the_connector(
    tmp_path: Path,
) -> None:
    composer = _composer(tmp_path)
    default_sigterm = signal.getsignal(signal.SIGTERM)

    async with composer.posix_process:
        assert signal.getsignal(signal.SIGTERM) is not default_sigterm  # else pytest would die
        signal.raise_signal(signal.SIGTERM)
        with (
            pytest.raises(OpeningInterruptedError),
            composer.connector.catalog(tmp_path / "catalog.db"),
        ):
            pass


@pytest.mark.asyncio
async def test_the_connector_copies_an_older_catalog_before_its_migrations(tmp_path: Path) -> None:
    with catalog_scope_at(tmp_path / "catalog.db", version=5):
        pass
    composer = _composer(tmp_path)

    with composer.connector.catalog(tmp_path / "catalog.db"):
        pass

    assert [prefix for prefix, _ in pre_migration_copies(tmp_path)] == ["catalog.db.pre-0006"]


@pytest.mark.asyncio
async def test_the_engine_never_matches_a_filename_past_4096_characters(tmp_path: Path) -> None:
    composer = _composer(tmp_path)
    padding = "x" * (4096 - len("keroro N°062B.avi"))

    at_most, past = [
        composer.engine.evaluate_file((FileCandidate(filename=f"keroro N°062B{name}.avi"),))
        for name in (padding, padding + "x")
    ]

    assert ([decision.target_id for decision in at_most], past) == (["062B"], [])


@pytest.mark.asyncio
async def test_each_notifier_is_a_new_one_sending_to_each_destination_the_config_lists(
    tmp_path: Path,
) -> None:
    composer = _composer(tmp_path)

    first, second = composer.notifier(), composer.notifier()

    operations = NotificationDestination(scheme="json", audience=Audience.OPERATIONS)
    assert (first is not second, first.destinations(), second.destinations()) == (
        True,
        (operations,),
        (operations,),
    )


@pytest.mark.asyncio
async def test_the_client_logs_in_to_amuled_at_its_address_with_the_config_s_password(
    *, tmp_path: Path, local_connection: sqlite3.Connection
) -> None:
    api = FakeAmuleApi()

    with FakeAmuleApiServer(api) as server:
        composer = _composer(tmp_path, amule_api_address=(server.host, server.port))
        async with composer.amule_client(local_connection) as client:
            request_bound = client.request_bound

    assert (api.logins, api.logouts, request_bound) == (1, 1, timedelta(seconds=60))


@pytest.mark.asyncio
async def test_the_node_s_id_is_written_at_its_first_start_and_read_at_the_next(
    *, tmp_path: Path, local_connection: sqlite3.Connection
) -> None:
    composer = _composer(tmp_path)

    first, next_start = (composer.resolve_node_id(local_connection) for _ in range(2))

    assert SqliteNodeIdStore(local_connection).read_node_id() == first == next_start


@pytest.mark.asyncio
async def test_each_webui_thread_is_a_new_one_serving_the_webui_at_its_address(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    with socket.socket() as probe:  # once closed, nothing listens on its port
        probe.bind(("127.0.0.1", 0))
        host, port = probe.getsockname()
    composer = _composer(tmp_path, webui_address=(host, port))
    serving = composer.webui_thread()

    async with serving, httpx.AsyncClient() as http:
        health = await http.get(f"http://{host}:{port}/health")

    assert (health.status_code, composer.webui_thread() is not serving) == (200, True)


async def _get(app: Starlette, *, path: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        return await http.get(path)


async def _post(app: Starlette, *, path: str, data: dict[str, str] | None = None) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        return await http.post(path, data=data)


@pytest.mark.asyncio
async def test_the_opened_app_reads_both_databases_on_read_connections_each_page_opens(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    composer = _ReadingOnlyProcessComposer(
        _config(tmp_path),
        webui_address=("127.0.0.1", 0),
        amule_api_address=("127.0.0.1", 9),
        amule_api_timeout_seconds=_WAIT_SECONDS,
    )
    SqliteNodeIdStore(local_connection).record_node_id(
        NodeId("reading-node"), created_at=datetime(2026, 6, 12, tzinfo=UTC)
    )
    insert_file(catalog_connection, native_id=_HASH)
    insert_observation(catalog_connection, native_id=_HASH, filename="Keroro N°062A.avi")
    insert_decision(catalog_connection, native_id=_HASH, target_id="062A", tier="catalog")

    with composer.open_app() as app:
        node, files = await _get(app, path="/node"), await _get(app, path="/files")

    assert ("reading-node" in node.text, 'title="Keroro N°062A.avi"' in files.text) == (True, True)


@pytest.mark.asyncio
async def test_the_node_page_and_the_health_read_the_alerts_the_crawl_opens(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    composer = _composer(tmp_path)
    composer.open_alert_store.set_open_alerts((UNREACHABLE,))

    with composer.open_app() as app:
        node, health = await _get(app, path="/node"), await _get(app, path="/health")

    assert "amuled unreachable" in node.text
    assert (health.status_code, health.json()["status"]) == (503, "DOWN")


@pytest.mark.asyncio
async def test_the_metrics_read_the_node_s_metrics_the_crawl_records(tmp_path: Path) -> None:
    composer = _composer(tmp_path)
    composer.node_metric_store.set_gauge(
        GaugeSetting(gauge=NodeGauge.DISK_FREE_BYTES, labels=None, value=1024.0)
    )

    with composer.open_app() as app:
        metrics = await _get(app, path="/metrics")

    assert "p2pwatch_download_disk_free_bytes 1024" in metrics.text


@pytest.mark.asyncio
async def test_the_console_reads_each_database_the_config_names(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    composer = _composer(tmp_path)
    insert_file(catalog_connection, native_id=_HASH)
    SqliteNodeIdStore(local_connection).record_node_id(
        NodeId("reading-node"), created_at=datetime(2026, 6, 12, tzinfo=UTC)
    )

    with composer.open_app() as app:
        catalog_query = await _post(
            app, path="/console.csv", data={"sql": "SELECT native_id FROM files", "db": "catalog"}
        )
        local_query = await _post(
            app,
            path="/console.csv",
            data={"sql": "SELECT node_id FROM node_identity", "db": "local"},
        )

    assert (_HASH in catalog_query.text, "reading-node" in local_query.text) == (True, True)


@pytest.mark.asyncio
async def test_a_restart_requests_the_node_s_shutdown_its_last_resort_set(tmp_path: Path) -> None:
    dump_traceback_later = _RecordingDumpTracebackLater()
    composer = _RecordedExitProcessComposer(
        _config(tmp_path), dump_traceback_later=dump_traceback_later
    )

    with composer.open_app() as app:
        restart = await _post(app, path="/controls/restart")

    assert (restart.status_code, composer.shutdown_request_store.is_shutdown_requested()) == (
        303,
        True,
    )
    assert dump_traceback_later.timers == [(15.0, True)]


@pytest.mark.asyncio
async def test_a_retry_records_its_action_for_the_crawl(tmp_path: Path) -> None:
    composer = _composer(tmp_path)
    file_id = FileKey(network=Network.ED2K, native_id=_HASH).file_id

    with composer.open_app() as app:
        retry = await _post(app, path=f"/controls/downloads/{file_id.hex()}/retry")

    assert (retry.status_code, composer.download_action_store.read_pending_actions()) == (
        303,
        (DownloadAction(file_id=file_id, kind=DownloadActionKind.RETRY),),
    )


@pytest.mark.asyncio
async def test_an_abandon_records_its_action_for_the_crawl(tmp_path: Path) -> None:
    composer = _composer(tmp_path)
    file_id = FileKey(network=Network.ED2K, native_id=_HASH).file_id

    with composer.open_app() as app:
        abandon = await _post(app, path=f"/controls/downloads/{file_id.hex()}/abandon")

    assert (abandon.status_code, composer.download_action_store.read_pending_actions()) == (
        303,
        (DownloadAction(file_id=file_id, kind=DownloadActionKind.ABANDON),),
    )


@pytest.mark.asyncio
async def test_a_resume_records_its_action_for_the_crawl(tmp_path: Path) -> None:
    composer = _composer(tmp_path)
    file_id = FileKey(network=Network.ED2K, native_id=_HASH).file_id

    with composer.open_app() as app:
        resume = await _post(app, path=f"/controls/downloads/{file_id.hex()}/resume")

    assert (resume.status_code, composer.download_action_store.read_pending_actions()) == (
        303,
        (DownloadAction(file_id=file_id, kind=DownloadActionKind.RESUME),),
    )


@pytest.mark.asyncio
async def test_both_read_connections_close_at_the_reads_exit(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    composer = _composer(tmp_path)

    with composer.open_reads() as reads:
        pass

    with pytest.raises(StoreError, match="closed database"):
        reads.describe_node_use_case.describe_node()  # local.db's
    with pytest.raises(StoreError, match="closed database"):
        reads.list_sources_use_case.list_sources(search_text=None, page=1)  # catalog.db's


@pytest.mark.asyncio
async def test_both_read_connections_close_at_the_reads_exit_on_an_error_in_its_body(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    composer = _composer(tmp_path)

    with pytest.raises(RuntimeError), composer.open_reads() as reads:
        raise RuntimeError("a read failed")

    with pytest.raises(StoreError, match="closed database"):
        reads.describe_node_use_case.describe_node()  # local.db's
    with pytest.raises(StoreError, match="closed database"):
        reads.list_sources_use_case.list_sources(search_text=None, page=1)  # catalog.db's


@pytest.mark.parametrize("missing", ["catalog.db", "local.db"])
@pytest.mark.asyncio
async def test_a_page_on_a_database_the_reads_cannot_open_answers_500_while_the_health_answers(
    *, tmp_path: Path, missing: str
) -> None:
    for database, scope in (("catalog.db", catalog_scope), ("local.db", local_scope)):
        if database != missing:
            with scope(tmp_path / database):
                pass
    with socket.socket() as probe:  # once closed, nothing listens on its port
        probe.bind(("127.0.0.1", 0))
        host, port = probe.getsockname()
    composer = _composer(tmp_path, webui_address=(host, port))
    # uvicorn closes the connection of a request whose page raised: none is kept for the next.
    no_keepalive = httpx.Limits(max_keepalive_connections=0)

    async with (
        composer.webui_thread() as webui_thread,
        httpx.AsyncClient(limits=no_keepalive) as http,
    ):
        node = await http.get(f"http://{host}:{port}/node")
        health = await http.get(f"http://{host}:{port}/health")
        serving = webui_thread.is_alive()

    assert (node.status_code, health.status_code, serving) == (500, 200, True)


@pytest.mark.asyncio
async def test_the_crawl_s_composer_builds_the_jobs_over_the_client_and_the_config_s_destinations(
    *,
    tmp_path: Path,
    catalog_connection: sqlite3.Connection,
    local_connection: sqlite3.Connection,
) -> None:
    composer = _composer(tmp_path)

    async with composer.webui_thread() as webui_thread:
        crawl = composer.crawl(
            catalog=catalog_connection,
            local=local_connection,
            amule_client=composer.amule_client(local_connection),
            webui_thread=webui_thread,
            node_id=NodeId("n1"),
        )
        names = [str(supervised.job) for supervised in crawl.jobs]

    assert names == [
        "webui thread watch",
        "status reading amuled",
        "search 'keroro' amuled ed2k",
        "search 'keroro' amuled kad",
        "stall watch amuled",
        "notification sending json operations",
    ]
