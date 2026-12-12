"""The reading composer: the webui's app on a reading thread's two connections, each page reading
the database or the process's store the crawl writes it in."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient, Response
from starlette.applications import Starlette

from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.in_memory_node_metric_store import InMemoryNodeMetricStore
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_id_store import SqliteNodeIdStore
from p2pwatch.application.services.request_shutdown_service import RequestShutdownService
from p2pwatch.composition.reading_composer import ReadingComposer
from p2pwatch.domain.crawler_config import LoadedConfig
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.observability.node_metric import GaugeSetting, NodeGauge
from p2pwatch.domain.status_reading import ClientStatus, StatusReading
from tests.fakes.adapters.driven.fake_last_resort_exit import FakeLastResortExit
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    database_connector,
    local_scope,
    reader_scope,
)
from tests.support.catalog_rows import (
    file_id,
    insert_decision,
    insert_file,
    insert_observation,
    insert_source,
    insert_source_observation,
    insert_source_variant,
)
from tests.support.composition.crawl_composer import loaded_config
from tests.support.domain.health_alerts import UNREACHABLE

_AMULED = ClientName("amuled")
_HASH = "a" * 32
_FILENAME = "Keroro N°062A Les demoiselles cambrioleuses.avi"
_TIME = FakeTime()
_LAST_RESORT_DELAY = timedelta(seconds=15)


def _config(tmp_path: Path) -> LoadedConfig:
    """The node's config files, its databases in ``tmp_path``."""
    loaded = loaded_config()
    return replace(
        loaded,
        crawler_config=replace(
            loaded.crawler_config,
            catalog_db_path=str(tmp_path / "catalog.db"),
            local_db_path=str(tmp_path / "local.db"),
        ),
    )


@pytest.fixture
def catalog(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """catalog.db as the crawl writes it."""
    with catalog_scope(tmp_path / "catalog.db") as connection:
        yield connection


@pytest.fixture
def local(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """local.db as the crawl writes it."""
    with local_scope(tmp_path / "local.db") as connection:
        yield connection


@pytest.fixture
def status_reading_store() -> InMemoryStatusReadingStore:
    return InMemoryStatusReadingStore((_AMULED,))


@pytest.fixture
def node_metric_store() -> InMemoryNodeMetricStore:
    return InMemoryNodeMetricStore()


@pytest.fixture
def open_alert_store() -> InMemoryOpenAlertStore:
    return InMemoryOpenAlertStore()


@pytest.fixture
def shutdown_request() -> AsyncioShutdownRequestStore:
    return AsyncioShutdownRequestStore()


@pytest.fixture
def armings() -> list[timedelta]:
    return []


@pytest.fixture
def request_shutdown_service(
    *, shutdown_request: AsyncioShutdownRequestStore, armings: list[timedelta]
) -> RequestShutdownService:
    return RequestShutdownService(
        shutdown_request,
        last_resort_exit=FakeLastResortExit(on_arming=armings.append),
        last_resort_delay=_LAST_RESORT_DELAY,
    )


@pytest.fixture
def app(
    *,
    tmp_path: Path,
    catalog: sqlite3.Connection,
    local: sqlite3.Connection,
    status_reading_store: InMemoryStatusReadingStore,
    node_metric_store: InMemoryNodeMetricStore,
    open_alert_store: InMemoryOpenAlertStore,
    request_shutdown_service: RequestShutdownService,
) -> Iterator[Starlette]:
    """The app of a reading composer on this thread's read connections to the two databases
    ``catalog`` and ``local`` created."""
    config = _config(tmp_path)
    with (
        reader_scope(tmp_path / "catalog.db") as catalog_reading,
        reader_scope(tmp_path / "local.db") as local_reading,
    ):
        yield ReadingComposer(
            config,
            catalog=catalog_reading,
            local=local_reading,
            connector=database_connector(),
            engine=MatchingEngine(
                config.matcher_config, targets=config.targets, max_filename_length=4096
            ),
            wall_clock=_TIME.wall,
            monotonic_clock=_TIME.monotonic,
            status_reading_reader=status_reading_store,
            node_metric_reader=node_metric_store,
            open_alert_reader=open_alert_store,
            request_shutdown_service=request_shutdown_service,
        ).app


async def _get(app: Starlette, *, path: str) -> Response:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path)


async def _post(app: Starlette, *, path: str, data: dict[str, str] | None = None) -> Response:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.post(path, data=data)


def _record_the_file(catalog: sqlite3.Connection) -> None:
    """A file seen under ``_FILENAME``, decided at the download tier on 062A."""
    insert_file(catalog, native_id=_HASH)
    insert_observation(catalog, native_id=_HASH, filename=_FILENAME)
    insert_decision(catalog, native_id=_HASH, target_id="062A", tier="download")


@pytest.mark.asyncio
async def test_the_dashboard_reads_the_node_in_local_db_and_the_coverage_in_catalog_db(
    *,
    app: Starlette,
    catalog: sqlite3.Connection,
    local: sqlite3.Connection,
    status_reading_store: InMemoryStatusReadingStore,
) -> None:
    SqliteNodeIdStore(local).record_node_id(NodeId("reading-node"), created_at=_TIME.wall.now())
    _record_the_file(catalog)
    status_reading_store.set_reading(
        _AMULED,
        reading=StatusReading(
            read_at=_TIME.wall.now(), status=ClientStatus(version="2.3.3", channels=())
        ),
        published_at=MonotonicInstant(nanoseconds=0),
    )

    dashboard = await _get(app, path="/")

    assert "<dd>reading-node</dd>" in dashboard.text
    assert "<dd>2.3.3</dd>" in dashboard.text
    coverage_062a = dashboard.text.split('<a href="/targets/062A">062A</a>')[1].split("</tr>")[0]
    assert "<td>download</td>" in coverage_062a


@pytest.mark.asyncio
async def test_the_files_page_lists_the_files_of_catalog_db(
    *, app: Starlette, catalog: sqlite3.Connection
) -> None:
    _record_the_file(catalog)

    files = await _get(app, path="/files")

    assert f'title="{_FILENAME}"' in files.text


@pytest.mark.asyncio
async def test_a_file_s_page_explains_its_decision_by_the_node_s_engine(
    *, app: Starlette, catalog: sqlite3.Connection
) -> None:
    _record_the_file(catalog)

    file_page = await _get(app, path=f"/files/{file_id(_HASH).hex()}")

    assert "<p>Target: 062A</p>" in file_page.text


@pytest.mark.asyncio
async def test_the_sources_page_lists_the_sources_of_catalog_db(
    *, app: Starlette, catalog: sqlite3.Connection
) -> None:
    insert_file(catalog, native_id=_HASH)
    insert_source(catalog, user_hash="b" * 32)
    variant_id = insert_source_variant(
        catalog, native_id=_HASH, user_hash="b" * 32, name="AnimuseeFMR"
    )
    insert_source_observation(catalog, variant_id=variant_id, observed_at_micros=1)

    sources = await _get(app, path="/sources")

    assert "AnimuseeFMR" in sources.text


@pytest.mark.asyncio
async def test_the_node_page_and_the_health_read_the_alerts_the_crawl_opens(
    *, app: Starlette, open_alert_store: InMemoryOpenAlertStore
) -> None:
    open_alert_store.set_open_alerts((UNREACHABLE,))

    node, health = await _get(app, path="/node"), await _get(app, path="/health")

    assert "amuled unreachable" in node.text
    assert (health.status_code, health.json()["status"]) == (503, "DOWN")


@pytest.mark.asyncio
async def test_the_metrics_read_the_node_s_metrics_the_crawl_records(
    *, app: Starlette, node_metric_store: InMemoryNodeMetricStore
) -> None:
    node_metric_store.set_gauge(
        GaugeSetting(gauge=NodeGauge.DISK_FREE_BYTES, labels=None, value=1024.0)
    )

    metrics = await _get(app, path="/metrics")

    assert "p2pwatch_download_disk_free_bytes 1024" in metrics.text


@pytest.mark.asyncio
async def test_the_console_reads_each_database_the_config_names(
    *, app: Starlette, catalog: sqlite3.Connection, local: sqlite3.Connection
) -> None:
    insert_file(catalog, native_id=_HASH)
    SqliteNodeIdStore(local).record_node_id(NodeId("reading-node"), created_at=_TIME.wall.now())

    catalog_query = await _post(
        app, path="/console.csv", data={"sql": "SELECT native_id FROM files", "db": "catalog"}
    )
    local_query = await _post(
        app, path="/console.csv", data={"sql": "SELECT node_id FROM node_identity", "db": "local"}
    )

    assert (_HASH in catalog_query.text, "reading-node" in local_query.text) == (True, True)


@pytest.mark.asyncio
async def test_a_restart_requests_the_node_s_shutdown(
    *, app: Starlette, shutdown_request: AsyncioShutdownRequestStore, armings: list[timedelta]
) -> None:
    restart = await _post(app, path="/controls/restart")

    assert (restart.status_code, shutdown_request.is_shutdown_requested(), armings) == (
        303,
        True,
        [_LAST_RESORT_DELAY],
    )
