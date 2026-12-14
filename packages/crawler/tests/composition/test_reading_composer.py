"""The reading composer: a page's reads on its request's two connections, each use case reading
the database or the process's store the crawl writes it in."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driven.in_memory_status_reading_store import InMemoryStatusReadingStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_node_id_store import SqliteNodeIdStore
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_tracked_download_store import (
    SqliteTrackedDownloadStore,
)
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.composition.reading_composer import ReadingComposer
from p2pwatch.domain.catalog_entry import CatalogEntrySort, SortDirection
from p2pwatch.domain.crawler_config import DownloadConfig, LoadedConfig
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import ClientName, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import MatchingEngine
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.monotonic_instant import MonotonicInstant
from p2pwatch.domain.status_reading import ClientStatus, StatusReading
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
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


def _config(tmp_path: Path, *, download: DownloadConfig | None) -> LoadedConfig:
    """The node's config files, its databases in ``tmp_path``, downloading where ``download`` is
    given."""
    loaded = loaded_config(download=download)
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
def open_alert_store() -> InMemoryOpenAlertStore:
    return InMemoryOpenAlertStore()


@pytest.fixture
def download() -> DownloadConfig | None:
    """No download section: a test parametrizing ``download`` gives one."""
    return None


@pytest.fixture
def reads(
    *,
    tmp_path: Path,
    catalog: sqlite3.Connection,
    local: sqlite3.Connection,
    status_reading_store: InMemoryStatusReadingStore,
    open_alert_store: InMemoryOpenAlertStore,
    download: DownloadConfig | None,
) -> Iterator[WebuiReads]:
    """The reads of a reading composer on this thread's read connections to the two databases
    ``catalog`` and ``local`` created."""
    config = _config(tmp_path, download=download)
    with (
        reader_scope(tmp_path / "catalog.db") as catalog_reading,
        reader_scope(tmp_path / "local.db") as local_reading,
    ):
        yield ReadingComposer(
            config,
            catalog=catalog_reading,
            local=local_reading,
            engine=MatchingEngine(
                config.matcher_config, targets=config.targets, max_filename_length=4096
            ),
            wall_clock=_TIME.wall,
            monotonic_clock=_TIME.monotonic,
            status_reading_reader=status_reading_store,
            open_alert_reader=open_alert_store,
        ).reads


def _record_the_file(catalog: sqlite3.Connection) -> None:
    """A file seen under ``_FILENAME``, decided at the download tier on 062A."""
    insert_file(catalog, native_id=_HASH)
    insert_observation(catalog, native_id=_HASH, filename=_FILENAME)
    insert_decision(catalog, native_id=_HASH, target_id="062A", tier="download")


def test_the_crawl_summary_reads_the_node_in_local_db_and_the_coverage_in_catalog_db(
    *,
    reads: WebuiReads,
    catalog: sqlite3.Connection,
    local: sqlite3.Connection,
    status_reading_store: InMemoryStatusReadingStore,
) -> None:
    SqliteNodeIdStore(local).record_node_id(NodeId("reading-node"), created_at=_TIME.wall.now())
    _record_the_file(catalog)
    reading = StatusReading(
        read_at=_TIME.wall.now(), status=ClientStatus(version="2.3.3", channels=())
    )
    status_reading_store.set_reading(
        _AMULED, reading=reading, published_at=MonotonicInstant(nanoseconds=0)
    )

    summary = reads.summarize_crawl_use_case.summarize_crawl()

    best_tier_by_target = {
        coverage.target_id: coverage.best_tier for coverage in summary.target_coverages
    }
    assert summary.node_state.node_id == "reading-node"
    assert [client_summary.reading for client_summary in summary.client_summaries] == [reading]
    assert best_tier_by_target[TargetId("062A")] is DecisionTier.DOWNLOAD


def test_the_files_listing_lists_the_files_of_catalog_db(
    *, reads: WebuiReads, catalog: sqlite3.Connection
) -> None:
    _record_the_file(catalog)

    file_listing = reads.list_files_use_case.list_files(
        target_id=None,
        tier=None,
        search_text=None,
        matched_only=True,
        sort=CatalogEntrySort.LATEST_SEEN,
        direction=SortDirection.DESC,
        page=1,
    )

    assert [
        catalog_entry.latest_observation.reported_file.filename
        for catalog_entry in file_listing.catalog_entries
    ] == [_FILENAME]


def test_a_file_s_description_explains_its_decision_by_the_node_s_engine(
    *, reads: WebuiReads, catalog: sqlite3.Connection
) -> None:
    _record_the_file(catalog)

    file_description = reads.describe_file_use_case.describe_file(
        file_id(_HASH), requested_since=None, requested_until=None
    )

    assert file_description is not None
    assert file_description.explanation is not None
    assert file_description.explanation.target_id == "062A"


def test_the_sources_listing_lists_the_sources_of_catalog_db(
    *, reads: WebuiReads, catalog: sqlite3.Connection
) -> None:
    insert_file(catalog, native_id=_HASH)
    insert_source(catalog, user_hash="b" * 32)
    variant_id = insert_source_variant(
        catalog, native_id=_HASH, user_hash="b" * 32, name="AnimuseeFMR"
    )
    insert_source_observation(catalog, variant_id=variant_id, observed_at_micros=1)

    source_listing = reads.list_sources_use_case.list_sources(search_text=None, page=1)

    assert [known_source.source_name for known_source in source_listing.known_sources] == [
        "AnimuseeFMR"
    ]


def test_the_node_s_description_reads_the_alerts_the_crawl_opens(
    *, reads: WebuiReads, open_alert_store: InMemoryOpenAlertStore
) -> None:
    open_alert_store.set_open_alerts((UNREACHABLE,))

    node_description = reads.describe_node_use_case.describe_node()

    assert node_description.open_alerts == (UNREACHABLE,)


_DOWNLOAD = DownloadConfig(
    poll_interval_seconds=30.0,
    min_free_bytes=1,
    lost_after=timedelta(days=1),
    output_directory="/data/downloads",
    reappeared_after=timedelta(hours=12),
    sources_interval=timedelta(minutes=5),
)


@pytest.mark.parametrize(
    ("download", "download_enabled"),
    [(_DOWNLOAD, True), (None, False)],
    ids=["download-on", "download-off"],
)
def test_the_node_s_description_says_whether_the_config_turns_its_download_on(
    *, reads: WebuiReads, download_enabled: bool
) -> None:
    node_description = reads.describe_node_use_case.describe_node()

    assert node_description.download_enabled is download_enabled


def test_the_node_s_description_reads_a_tracked_download_s_size_in_catalog_db(
    *, reads: WebuiReads, catalog: sqlite3.Connection, local: sqlite3.Connection
) -> None:
    file = FileKey(network=Network.ED2K, native_id=_HASH)
    insert_file(catalog, native_id=_HASH, size_bytes=734_003_200)
    SqliteTrackedDownloadStore(local).record_queued(
        file, target_id=TargetId("062A"), queued_at=_TIME.wall.now()
    )

    node_description = reads.describe_node_use_case.describe_node()

    assert node_description.size_bytes_by_file == {file: 734_003_200}
