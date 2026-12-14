"""TDD tests for the Starlette application (adapters/driving/webui/app.py, Task 11)."""

import asyncio
import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePath
from typing import Any
from urllib.parse import urlencode

import pytest
import yaml
from httpx import ASGITransport, AsyncClient, Response
from jinja2 import Environment, FileSystemLoader, UndefinedError, meta
from starlette.applications import Starlette
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from p2pwatch.adapters.driven.config.targets_schema import targets_from_document
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driving.webui.app import (
    _catalog_entry_view_models,
    _normalize_direction,
    _normalize_sort,
    _resolve_target_display,
    _search_bar,
    _sort_headers,
    _tier_facets,
    build_app,
)
from p2pwatch.adapters.driving.webui.view_models import DecisionCellViewModel, HiddenInputViewModel
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.application.ports.driving.describe_file_use_case import FileDescription
from p2pwatch.application.ports.driving.describe_node_use_case import NodeDescription
from p2pwatch.application.ports.driving.describe_source_name_use_case import SourceNameDescription
from p2pwatch.application.ports.driving.describe_source_use_case import SourceDescription
from p2pwatch.application.ports.driving.list_files_use_case import FileListing
from p2pwatch.application.ports.driving.list_node_metrics_use_case import (
    ListNodeMetricsUseCase,
    NodeMetricListing,
)
from p2pwatch.application.ports.driving.list_sources_use_case import SourceListing
from p2pwatch.application.ports.driving.run_console_query_use_case import ConsoleQueryRun
from p2pwatch.application.ports.driving.summarize_crawl_use_case import (
    ClientSummary,
    CrawlSummary,
    SummarizeCrawlUseCase,
)
from p2pwatch.application.services.describe_health_service import DescribeHealthService
from p2pwatch.domain.catalog_entry import CatalogEntry, CatalogEntrySort, SortDirection
from p2pwatch.domain.console_query import QueryFailure
from p2pwatch.domain.coverage import TargetCoverage, TargetCoverageStatus
from p2pwatch.domain.download.states import DownloadState, FailureReason, WaitingReason
from p2pwatch.domain.file_history import FileHistory
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.file_target_decision import DatedDecision
from p2pwatch.domain.health.external_dependency import HealthAlert
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import Channel, ClientName, FileId, Keyword, NodeId, SourceId
from p2pwatch.domain.interval import Interval
from p2pwatch.domain.known_source import KnownSource
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import DecisionRecord, Explanation
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.node_state import NodeState, TrackedDownload
from p2pwatch.domain.observability.events import (
    ClientUnreachable,
    ClientUnreachableAlertEnded,
    ProgressStalledAlert,
    ProgressStalledAlertEnded,
)
from p2pwatch.domain.observability.node_metric import NodeGauge, NodeMetricSample
from p2pwatch.domain.observation import FileObservation, ReportedFile
from p2pwatch.domain.search.backoff import BackoffKey, BackoffState
from p2pwatch.domain.sharing_period import SharingPeriod
from p2pwatch.domain.source import SourceKey, SourceRole
from p2pwatch.domain.source_history import SourceHistory, SourceNameHistory, SourceUnderName
from p2pwatch.domain.status_reading import ChannelStatus, ClientStatus, StatusReading
from p2pwatch.domain.watched_activity import WatchedCrawl
from tests.fakes.adapters.driven.fake_time import FakeTime
from tests.fakes.adapters.driven.fake_webui_reads_scope import FakeWebuiReadsScope
from tests.fakes.application.services.fake_abandon_download_use_case import (
    FakeAbandonDownloadUseCase,
)
from tests.fakes.application.services.fake_describe_file_use_case import (
    DescribeFileCall,
    FakeDescribeFileUseCase,
)
from tests.fakes.application.services.fake_describe_node_use_case import FakeDescribeNodeUseCase
from tests.fakes.application.services.fake_describe_source_name_use_case import (
    DescribeSourceNameCall,
    FakeDescribeSourceNameUseCase,
)
from tests.fakes.application.services.fake_describe_source_use_case import (
    DescribeSourceCall,
    FakeDescribeSourceUseCase,
)
from tests.fakes.application.services.fake_held_summarize_crawl_use_case import (
    FakeHeldSummarizeCrawlUseCase,
)
from tests.fakes.application.services.fake_list_files_use_case import (
    FakeListFilesUseCase,
    ListFilesCall,
)
from tests.fakes.application.services.fake_list_node_metrics_use_case import (
    FakeListNodeMetricsUseCase,
)
from tests.fakes.application.services.fake_list_sources_use_case import (
    FakeListSourcesUseCase,
    ListSourcesCall,
)
from tests.fakes.application.services.fake_request_shutdown_use_case import (
    FakeRequestShutdownUseCase,
)
from tests.fakes.application.services.fake_resume_download_use_case import (
    FakeResumeDownloadUseCase,
)
from tests.fakes.application.services.fake_retry_download_use_case import (
    FakeRetryDownloadUseCase,
)
from tests.fakes.application.services.fake_run_console_query_use_case import (
    FakeRunConsoleQueryUseCase,
)
from tests.fakes.application.services.fake_summarize_crawl_use_case import FakeSummarizeCrawlUseCase
from tests.support.domain.health_alerts import UNREACHABLE, WORK_BUGS

# ---------------------------------------------------------------------------
# Parsed-config helpers (since P4a build_app takes already-parsed config)
# ---------------------------------------------------------------------------

TEST_HASH = "aabbccdd00112233aabbccdd00112233"
SEEN_AT = "2026-06-22T10:00:00.000000+00:00"
_AMULE_URL = "http://localhost:4711"
_TARGETS_FILE = PurePath("targets.yml")
# Wednesday 2026-10-14 20:00 UTC: the period tables read the 7 days before it.
_FAKE_TIME = FakeTime(datetime(2026, 10, 14, 20, 0, tzinfo=UTC))
_WALL_CLOCK = _FAKE_TIME.wall


@dataclass(kw_only=True, frozen=True)
class _Controls:
    """The controls' use cases' fakes, ``calls`` the operations the routes called on them."""

    request_shutdown_use_case: FakeRequestShutdownUseCase = field(
        default_factory=FakeRequestShutdownUseCase
    )
    retry_download_use_case: FakeRetryDownloadUseCase = field(
        default_factory=FakeRetryDownloadUseCase
    )
    abandon_download_use_case: FakeAbandonDownloadUseCase = field(
        default_factory=FakeAbandonDownloadUseCase
    )
    resume_download_use_case: FakeResumeDownloadUseCase = field(
        default_factory=FakeResumeDownloadUseCase
    )

    @property
    def calls(self) -> list[str]:
        retry_file_ids = self.retry_download_use_case.file_ids
        retries = [f"retry_download {file_id.hex()}" for file_id in retry_file_ids]
        abandon_file_ids = self.abandon_download_use_case.file_ids
        abandons = [f"abandon_download {file_id.hex()}" for file_id in abandon_file_ids]
        resume_file_ids = self.resume_download_use_case.file_ids
        resumes = [f"resume_download {file_id.hex()}" for file_id in resume_file_ids]
        return [*self.request_shutdown_use_case.calls, *retries, *abandons, *resumes]


# The read-path fixtures never call the controls.
_NO_CONTROLS = _Controls()
_NODE_STATE = NodeState(
    node_id=NodeId("node-test-001"),
    created_at=datetime(2024, 1, 1, tzinfo=UTC),
    downloads=(),
    backoff_state_by_key={},
)
_CRAWL_SUMMARY = CrawlSummary(
    client_summaries=(),
    node_state=_NODE_STATE,
    target_coverages=(
        TargetCoverage(
            target_id=TargetId("062A"),
            status=TargetCoverageStatus.NONE,
            best_tier=None,
            file_count=0,
        ),
    ),
)
_SUMMARIZE_CRAWL_USE_CASE = FakeSummarizeCrawlUseCase(_CRAWL_SUMMARY)
_DESCRIBE_NODE_USE_CASE = FakeDescribeNodeUseCase(
    NodeDescription(
        node_state=_NODE_STATE, open_alerts=(), size_bytes_by_file={}, download_enabled=True
    )
)
_NO_LIST_FILES_USE_CASE = FakeListFilesUseCase(
    FileListing(
        catalog_entries=(),
        page=1,
        has_next_page=False,
        matched_file_count=0,
        total_file_count=0,
        file_count_by_tier={},
    )
)
# What /files asks for with no parameter.
_DEFAULT_CALL = ListFilesCall(
    target_id=None,
    tier=None,
    search_text=None,
    matched_only=True,
    sort=CatalogEntrySort.LATEST_SEEN,
    direction=SortDirection.DESC,
    page=1,
)
_NO_DESCRIBE_FILE_USE_CASE = FakeDescribeFileUseCase(None)
_NO_LIST_SOURCES_USE_CASE = FakeListSourcesUseCase(
    SourceListing(known_sources=(), page=1, has_next_page=False, source_count=0)
)
_NO_DESCRIBE_SOURCE_USE_CASE = FakeDescribeSourceUseCase(None)
_NO_DESCRIBE_SOURCE_NAME_USE_CASE = FakeDescribeSourceNameUseCase(None)
# These tests run no console query: ``test_app_console.py`` does.
_NO_RUN_CONSOLE_QUERY_USE_CASE = FakeRunConsoleQueryUseCase(
    ConsoleQueryRun(query_answer=QueryFailure(message=""), row_cap=1000)
)
_NO_LIST_NODE_METRICS_USE_CASE = FakeListNodeMetricsUseCase(
    NodeMetricListing(samples_by_node_metric={})
)
_FILE = FileKey(network=Network.ED2K, native_id=TEST_HASH)
_OBSERVATION = FileObservation(
    reported_file=ReportedFile(
        file=_FILE,
        filename="keroro_s2e62a_vf.avi",
        size_bytes=100_000_000,
        source_count=5,
        keyword=Keyword("keroro"),
    ),
    observed_at=datetime.fromisoformat(SEEN_AT),
    node_id=NodeId("n1"),
)
_DECISION = DatedDecision(
    file=_FILE,
    decision=DecisionRecord(
        target_id=TargetId("062A"), rule_name="catalog", tier=DecisionTier.CATALOG
    ),
    decided_at=datetime.fromisoformat(SEEN_AT),
    node_id=NodeId("n1"),
)
_WEEK = Interval(since=_WALL_CLOCK.now() - timedelta(days=7), until=_WALL_CLOCK.now())
# One file seen once under one name, decided on 062A, with no source and no explanation.
_FILE_DESCRIPTION = FileDescription(
    file_history=FileHistory(
        file=_FILE,
        observations=(_OBSERVATION,),
        latest_observation=_OBSERVATION,
        decisions=(_DECISION,),
        known_filenames=(),
    ),
    sharing_periods=(),
    explanation=None,
    interval=_WEEK,
    now=_WALL_CLOCK.now(),
)


def _app_on_fakes(
    *,
    summarize_crawl_use_case: SummarizeCrawlUseCase = _SUMMARIZE_CRAWL_USE_CASE,
    node_state: NodeState = _NODE_STATE,
    list_files_use_case: FakeListFilesUseCase = _NO_LIST_FILES_USE_CASE,
    describe_file_use_case: FakeDescribeFileUseCase = _NO_DESCRIBE_FILE_USE_CASE,
    list_sources_use_case: FakeListSourcesUseCase = _NO_LIST_SOURCES_USE_CASE,
    describe_source_use_case: FakeDescribeSourceUseCase = _NO_DESCRIBE_SOURCE_USE_CASE,
    describe_source_name_use_case: FakeDescribeSourceNameUseCase = (
        _NO_DESCRIBE_SOURCE_NAME_USE_CASE
    ),
    target_segments: tuple[TargetSegment, ...] | None = None,
    controls: _Controls = _NO_CONTROLS,
    amule_url: str = _AMULE_URL,
    list_node_metrics_use_case: ListNodeMetricsUseCase = _NO_LIST_NODE_METRICS_USE_CASE,
    open_alerts: tuple[OpenAlert, ...] = (),
    download_enabled: bool = True,
    size_bytes_by_file: Mapping[FileKey, int] | None = None,
) -> Starlette:
    import p2pwatch.adapters.driving.webui

    webui_directory = Path(p2pwatch.adapters.driving.webui.__file__).parent
    open_alert_store = InMemoryOpenAlertStore()
    open_alert_store.set_open_alerts(open_alerts)
    return build_app(
        target_segments=_targets() if target_segments is None else target_segments,
        templates_directory=webui_directory / "templates",
        static_directory=webui_directory / "static",
        request_shutdown_use_case=controls.request_shutdown_use_case,
        retry_download_use_case=controls.retry_download_use_case,
        abandon_download_use_case=controls.abandon_download_use_case,
        resume_download_use_case=controls.resume_download_use_case,
        reads_scope=FakeWebuiReadsScope(
            WebuiReads(
                summarize_crawl_use_case=summarize_crawl_use_case,
                describe_node_use_case=FakeDescribeNodeUseCase(
                    NodeDescription(
                        node_state=node_state,
                        open_alerts=open_alerts,
                        size_bytes_by_file=size_bytes_by_file or {},
                        download_enabled=download_enabled,
                    )
                ),
                list_files_use_case=list_files_use_case,
                describe_file_use_case=describe_file_use_case,
                list_sources_use_case=list_sources_use_case,
                describe_source_use_case=describe_source_use_case,
                describe_source_name_use_case=describe_source_name_use_case,
            )
        ),
        amule_url=amule_url,
        run_console_query_use_case=_NO_RUN_CONSOLE_QUERY_USE_CASE,
        list_node_metrics_use_case=list_node_metrics_use_case,
        describe_health_use_case=DescribeHealthService(open_alert_store),
    )


async def _page(app: Starlette, *, url: str) -> str:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(url)
    assert resp.status_code == 200
    return resp.text


def _listing(*catalog_entries: CatalogEntry) -> FileListing:
    return FileListing(
        catalog_entries=catalog_entries,
        page=1,
        has_next_page=False,
        matched_file_count=0,
        total_file_count=0,
        file_count_by_tier={},
    )


def _one_file(*decisions: DecisionRecord) -> FileListing:
    return _listing(_catalog_entry(decisions=decisions))


async def _files_page(
    url: str,
    *,
    file_listing: FileListing | None = None,
    target_segments: tuple[TargetSegment, ...] | None = None,
) -> tuple[str, ListFilesCall]:
    """The page rendered from ``file_listing`` (one catalog-tier file by default), and its call."""
    if file_listing is None:
        file_listing = _one_file(_decision(TargetId("062A"), tier="catalog"))
    list_files_use_case = FakeListFilesUseCase(file_listing)
    app = _app_on_fakes(list_files_use_case=list_files_use_case, target_segments=target_segments)
    text = await _page(app, url=url)
    (call,) = list_files_use_case.calls
    return text, call


def _detail_url(native_id: str) -> str:
    return f"/files/{FileKey(network=Network.ED2K, native_id=native_id).file_id.hex()}"


async def _file_response(
    url: str, *, file_description: FileDescription | None = _FILE_DESCRIPTION
) -> tuple[Response, list[DescribeFileCall]]:
    """The file page's response, rendered from ``file_description``, and its calls."""
    describe_file_use_case = FakeDescribeFileUseCase(file_description)
    app = _app_on_fakes(describe_file_use_case=describe_file_use_case)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(url)
    return response, describe_file_use_case.calls


def _query(since: datetime, *, until: datetime, **kept: str) -> str:
    """An interval's query string, in the webui's time format."""
    ends = {"from": f"{since:%Y-%m-%d %H:%M:%S}Z", "to": f"{until:%Y-%m-%d %H:%M:%S}Z"}
    return urlencode({**kept, **ends})


def _href(path: str, *, since: datetime, until: datetime, **kept: str) -> str:
    """An interval's link as the page escapes it."""
    return f'href="{path}?{_query(since, until=until, **kept)}"'.replace("&", "&amp;")


def _targets() -> tuple[TargetSegment, ...]:
    return targets_from_document(
        yaml.safe_load(
            """\
episodes:
  - season: 2
    seasonal_number: 11
    absolute_number: 62
    segments:
      - letter: a
        title: "La Grenouille Cosmique"
"""
        ),
        file_path=_TARGETS_FILE,
    )


# ---------------------------------------------------------------------------
# Fixture: app with data
# ---------------------------------------------------------------------------


@pytest.fixture
def populated_app() -> tuple[Starlette, str]:
    """The app on fakes describing one file, one source and one name."""
    app = _app_on_fakes(
        describe_file_use_case=FakeDescribeFileUseCase(_FILE_DESCRIPTION),
        describe_source_use_case=FakeDescribeSourceUseCase(_SOURCE_DESCRIPTION),
        describe_source_name_use_case=FakeDescribeSourceNameUseCase(_SOURCE_NAME_DESCRIPTION),
    )
    return app, TEST_HASH


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def _health(*open_alerts: OpenAlert) -> tuple[int, Any]:
    app = _app_on_fakes(open_alerts=open_alerts)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")
    return resp.status_code, resp.json()


@pytest.mark.asyncio
async def test_health_is_503_naming_each_alert_open_by_its_first_line() -> None:
    assert await _health(UNREACHABLE, WORK_BUGS) == (
        503,
        {
            "status": "DOWN",
            "checks": [
                {"name": "amuled unreachable for 2 min", "status": "DOWN"},
                {
                    "name": "status reading amuled: a bug at each of its latest 3 iterations",
                    "status": "DOWN",
                },
            ],
        },
    )


_KAD_CRAWL = WatchedCrawl(client_name=ClientName("amuled"), channel=Channel("kad"))
_STALLED = OpenAlert(
    alert=HealthAlert(
        when_failing=ProgressStalledAlert(
            activity=_KAD_CRAWL, stalled_for_seconds=900.0, node_id=NodeId("n1")
        ),
        when_healthy_again=ProgressStalledAlertEnded(activity=_KAD_CRAWL, node_id=NodeId("n1")),
    ),
    opened_at=datetime(2026, 6, 12, 14, 15, tzinfo=UTC),
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("open_alert", "first_line"),
    [
        (UNREACHABLE, "amuled unreachable for 2 min"),
        (_STALLED, "search stalled on amuled kad for 15 min"),
    ],
    ids=["an-outage", "a-stall"],
)
async def test_health_is_503_under_an_outage_or_a_stall_alert_alone(
    *, open_alert: OpenAlert, first_line: str
) -> None:
    assert await _health(open_alert) == (
        503,
        {"status": "DOWN", "checks": [{"name": first_line, "status": "DOWN"}]},
    )


@pytest.mark.asyncio
async def test_health_is_200_with_no_alert_open() -> None:
    assert await _health() == (200, {"status": "UP", "checks": []})


@pytest.mark.asyncio
async def test_metrics_serve_the_listing_as_prometheus_text_whatever_the_accept_header() -> None:
    node_metric_listing = NodeMetricListing(
        samples_by_node_metric={
            NodeGauge.DISK_FREE_BYTES: (
                NodeMetricSample(node_metric=NodeGauge.DISK_FREE_BYTES, labels=(), value=5_000.0),
            )
        }
    )
    app = _app_on_fakes(list_node_metrics_use_case=FakeListNodeMetricsUseCase(node_metric_listing))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/metrics", headers={"Accept": "application/openmetrics-text"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
    assert "p2pwatch_download_disk_free_bytes 5000.0" in resp.text.splitlines()


@pytest.mark.asyncio
async def test_a_slow_page_holds_neither_the_health_the_metrics_nor_another_page() -> None:
    release = threading.Event()
    summarize_crawl_use_case = FakeHeldSummarizeCrawlUseCase(
        _CRAWL_SUMMARY, release=release, timeout_seconds=5.0
    )
    app = _app_on_fakes(summarize_crawl_use_case=summarize_crawl_use_case)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        dashboard = asyncio.create_task(client.get("/"))
        await asyncio.to_thread(summarize_crawl_use_case.reading.wait, 5.0)
        meanwhile = await asyncio.wait_for(
            asyncio.gather(*(client.get(path) for path in ("/health", "/metrics", "/node"))), 1.0
        )
        release.set()
        await dashboard

    # Released by the test, not at the end of its 5 s: the three answered while it waited.
    assert summarize_crawl_use_case.released
    assert [response.status_code for response in meanwhile] == [200, 200, 200]


async def _coverage_cells(coverage: TargetCoverage) -> list[str]:
    summary = replace(_CRAWL_SUMMARY, target_coverages=(coverage,))
    text = await _page(
        _app_on_fakes(summarize_crawl_use_case=FakeSummarizeCrawlUseCase(summary)), url="/"
    )
    return re.findall(r"<td>(.*?)</td>", text[text.index("<h2>Target coverage</h2>") :])


@pytest.mark.asyncio
async def test_dashboard_shows_each_target_coverage_with_its_title() -> None:
    coverage = TargetCoverage(
        target_id=TargetId("062A"),
        status=TargetCoverageStatus.FOUND,
        best_tier=DecisionTier.DOWNLOAD,
        file_count=2,
    )
    assert await _coverage_cells(coverage) == [
        '<a href="/targets/062A">062A</a>',
        *("La Grenouille Cosmique", "found", "download", "2"),
    ]


@pytest.mark.asyncio
async def test_dashboard_shows_a_target_without_a_best_tier_as_a_dot() -> None:
    coverage = TargetCoverage(
        target_id=TargetId("062A"), status=TargetCoverageStatus.NONE, best_tier=None, file_count=0
    )
    assert (await _coverage_cells(coverage))[2:] == ["none", "·", "0"]


@pytest.mark.asyncio
async def test_files_asks_for_the_first_page_of_matched_files_by_latest_seen() -> None:
    text, call = await _files_page("/files")
    assert call == _DEFAULT_CALL
    assert TEST_HASH[:8] in text


@pytest.mark.asyncio
async def test_files_default_summarizes_the_matched_files_and_offers_all() -> None:
    listing = replace(_listing(), matched_file_count=3, total_file_count=1234)
    text, _ = await _files_page("/files", file_listing=listing)
    assert "Showing matched files only: 3 of 1,234 catalogued." in text
    assert 'href="/files?show_unmatched=1">Show all catalogued files' in text


@pytest.mark.asyncio
async def test_files_toggle_preserves_active_filter() -> None:
    """The matched→all toggle must carry the active search (spec §5: filters preserved)."""
    text, call = await _files_page("/files?search=keroro")
    assert call == replace(_DEFAULT_CALL, search_text="keroro")
    # Jinja2 autoescapes "&" to "&amp;" inside the href attribute.
    assert 'href="/files?search=keroro&amp;show_unmatched=1">Show all catalogued files' in text


@pytest.mark.parametrize(
    ("key", "old_key", "filtered_call"),
    [
        ("search", "q", replace(_DEFAULT_CALL, search_text="001A")),
        ("target_id", "target", replace(_DEFAULT_CALL, target_id="001A")),
    ],
)
@pytest.mark.asyncio
async def test_files_filters_on_its_query_key_and_ignores_the_4x_one(
    *, key: str, old_key: str, filtered_call: ListFilesCall
) -> None:
    _, filtered = await _files_page(f"/files?{key}=001A")
    _, unfiltered = await _files_page(f"/files?{old_key}=001A")
    assert filtered == filtered_call
    assert unfiltered == _DEFAULT_CALL


@pytest.mark.asyncio
async def test_files_show_unmatched_reveals_and_toggles_back() -> None:
    """/files?show_unmatched=1 asks for the whole catalogue; toggle points back to matched-only."""
    listing = replace(_listing(), matched_file_count=0, total_file_count=1)
    text, call = await _files_page("/files?show_unmatched=1", file_listing=listing)
    assert call == replace(_DEFAULT_CALL, matched_only=False)
    assert "Showing all catalogued files: 1 catalogued (0 matched)." in text
    assert 'href="/files">Matched only' in text  # toggle drops the param → bare /files


def _history(**changes: Any) -> FileHistory:
    return replace(_FILE_DESCRIPTION.file_history, **changes)


async def _file_page(file_description: FileDescription = _FILE_DESCRIPTION) -> str:
    """The file page rendered from ``file_description``, with no space between tags."""
    response, _ = await _file_response(_detail_url(TEST_HASH), file_description=file_description)
    assert response.status_code == 200
    return re.sub(r">\s+<", "><", response.text)


@pytest.mark.asyncio
async def test_file_page_shows_the_network_the_native_id_the_size_and_the_ed2k_link() -> None:
    page = await _file_page()
    link = f"ed2k://|file|keroro_s2e62a_vf.avi|100000000|{TEST_HASH}|/"
    assert "<dt>Network</dt><dd>ed2k</dd>" in page
    assert f"<dt>Native ID</dt><dd>{TEST_HASH}</dd>" in page
    assert "<dt>Size</dt><dd>100000000</dd>" in page
    assert f'<dt>eD2k link</dt><dd><a href="{link}">{link}</a></dd>' in page
    assert "eD2k hash" not in page
    assert "AICH" not in page


@pytest.mark.asyncio
async def test_file_page_shows_each_decision_with_its_rule_tier_and_instant() -> None:
    decisions = tuple(
        DatedDecision(
            file=_FILE,
            decision=DecisionRecord(
                target_id=target_id, rule_name="numero_nu_confirmed", tier=DecisionTier.DOWNLOAD
            ),
            decided_at=at,
            node_id=NodeId("n1"),
        )
        for target_id, at in (
            (TargetId("072A"), _OBSERVATION.observed_at),
            (TargetId("072B"), _WALL_CLOCK.now()),
        )
    )
    page = await _file_page(replace(_FILE_DESCRIPTION, file_history=_history(decisions=decisions)))
    for target_id, decided_at in (("072A", SEEN_AT), ("072B", "2026-10-14T20:00:00.000000+00:00")):
        terms = ("Target", target_id), ("Rule", "numero_nu_confirmed"), ("Tier", "download")
        cells = "".join(f"<dt>{term}</dt><dd>{definition}</dd>" for term, definition in terms)
        assert f"<dl>{cells}<dt>Decided at</dt><dd>{decided_at}</dd></dl>" in page
    assert "No matching decision." not in page


@pytest.mark.parametrize(
    ("query", "requested_since", "requested_until"),
    [
        ("", None, None),
        (
            "from=2026-10-14+19%3A00%3A00Z&to=2026-10-14+20%3A00%3A00Z",
            datetime(2026, 10, 14, 19, tzinfo=UTC),
            datetime(2026, 10, 14, 20, tzinfo=UTC),
        ),
        (
            "from=2026-10-08T00%3A00%3A00&to=2026-10-11T00%3A00%3A00",
            datetime(2026, 10, 8, tzinfo=UTC),
            datetime(2026, 10, 11, tzinfo=UTC),
        ),
        (
            "from=2026-10-11+00%3A00%3A00Z&to=2026-10-08+00%3A00%3A00Z",
            datetime(2026, 10, 11, tzinfo=UTC),
            datetime(2026, 10, 8, tzinfo=UTC),
        ),
        ("from=yesterday&to=2026-10-11+00%3A00%3A00Z", None, datetime(2026, 10, 11, tzinfo=UTC)),
    ],
    ids=["none", "preset", "custom", "inverted", "malformed"],
)
@pytest.mark.asyncio
async def test_file_page_asks_for_its_file_over_the_ends_its_query_names(
    *, query: str, requested_since: datetime | None, requested_until: datetime | None
) -> None:
    # The service resolves the interval: an inverted or a malformed end reaches it as read.
    response, calls = await _file_response(f"{_detail_url(TEST_HASH)}?{query}")
    assert response.status_code == 200
    assert calls == [
        DescribeFileCall(
            file_id=_FILE.file_id, requested_since=requested_since, requested_until=requested_until
        )
    ]


@pytest.mark.asyncio
async def test_file_page_of_a_file_the_catalog_does_not_hold_is_a_styled_404() -> None:
    # The ed2k hash is a well-formed id, but not a file's.
    response, calls = await _file_response(f"/files/{TEST_HASH}", file_description=None)
    assert response.status_code == 404
    assert "not found" in response.text.lower()
    assert calls == [
        DescribeFileCall(
            file_id=FileId(bytes.fromhex(TEST_HASH)), requested_since=None, requested_until=None
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "malformed",
    ["zz", _FILE.file_id.hex().upper(), _FILE.file_id.hex()[:31], " " * 32],
)
async def test_file_page_of_a_malformed_file_id_is_a_404_that_asks_for_nothing(
    malformed: str,
) -> None:
    response, calls = await _file_response(f"/files/{malformed}")
    assert response.status_code == 404
    assert "not found" in response.text.lower()
    assert calls == []


@pytest.mark.asyncio
async def test_files_list_links_each_file_to_its_file_id() -> None:
    text, _ = await _files_page("/files")
    assert f'<a href="{_detail_url(TEST_HASH)}">{TEST_HASH[:8]}…</a>' in text


@pytest.mark.asyncio
async def test_file_page_shows_the_explanation_its_use_case_gives() -> None:
    explanation = Explanation(
        target_id=TargetId("072B"),
        rules_fired=("title_review",),
        conditions_matched=("ita", "keroro", "title_hit"),
        coverage_values=(("title_hit", 2 / 3),),
        vetoes_fired=("ita",),
    )
    page = await _file_page(replace(_FILE_DESCRIPTION, explanation=explanation))
    assert (
        "<p>Evaluated against the current configuration</p><p>Target: 072B</p>"
        "<p>Rules fired:</p><ul><li>title_review</li></ul>"
        "<p>Matched conditions:</p><ul><li>ita</li><li>keroro</li><li>title_hit</li></ul>"
        "<p>Coverage values:</p><ul><li>title_hit: 0.67</li></ul>"
        "<p>Vetoes fired:</p><ul><li>ita</li></ul>"
    ) in page
    assert "No explanation available." not in page


@pytest.mark.asyncio
async def test_file_page_timeline_shows_each_observation_as_one_plain_line() -> None:
    page = await _file_page()
    assert _row("keroro_s2e62a_vf.avi", "5", "keroro", SEEN_AT) in page
    assert "Times seen" not in page


_USER = "1f2e" * 8
_SOURCE = SourceKey(network=Network.ED2K, native_id=_USER)
_SOURCE_LINK = f'<a href="/sources/{_SOURCE.source_id.hex()}">1f2e1f2e…</a>'


def _row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"


@pytest.mark.asyncio
async def test_file_page_shows_its_source_history_in_the_order_read() -> None:
    sending = SharingPeriod(
        file=_FILE,
        source=_SOURCE,
        source_name="AnimuseeFMR",
        role=SourceRole.SENDING,
        server=None,
        connectable=None,
        first_seen_at=datetime(2026, 10, 13, 20, 1, 30, tzinfo=UTC),
        last_seen_at=datetime(2026, 10, 13, 22, 52, 10, tzinfo=UTC),
        received_bytes=10_485_760,
        node_id=NodeId("n1"),
    )
    queued = SharingPeriod(
        file=_FILE,
        source=_SOURCE,
        source_name="AnimuseeFMR",
        role=SourceRole.QUEUED,
        server="198.51.100.7:4661",
        connectable=False,
        first_seen_at=datetime(2026, 10, 13, 20, 0, 30, tzinfo=UTC),
        last_seen_at=datetime(2026, 10, 13, 20, 1, tzinfo=UTC),
        received_bytes=0,
        node_id=NodeId("n2"),
    )
    page = await _file_page(replace(_FILE_DESCRIPTION, sharing_periods=(sending, queued)))
    name = '<a href="/sources/name?source_name=AnimuseeFMR">AnimuseeFMR</a>'
    sending_line = _row(
        name, _SOURCE_LINK, "sending", "unknown", "unknown",
        "2026-10-13 20:01:30Z", "2026-10-13 22:52:10Z", "10 MB", "1 KB/s", "n1",
    )  # fmt: skip
    queued_line = _row(
        name, _SOURCE_LINK, "queued", "198.51.100.7:4661", "no",
        "2026-10-13 20:00:30Z", "2026-10-13 20:01:00Z", "", "", "n2",
    )  # fmt: skip
    assert "<h2>Source history</h2>" in page
    assert "<th>Server</th>" in page
    assert "<th>Connectable</th>" in page
    assert page.index("<h2>Observations</h2>") < page.index("<h2>Source history</h2>")
    assert 0 < page.index(sending_line) < page.index(queued_line)


@pytest.mark.asyncio
async def test_file_page_links_only_the_name_or_the_hash_a_period_has() -> None:
    at, queued = datetime(2026, 10, 13, 20, tzinfo=UTC), SourceRole.QUEUED
    unnamed = SharingPeriod(
        file=_FILE,
        source=_SOURCE,
        source_name=None,
        role=queued,
        server=None,
        connectable=True,
        first_seen_at=at,
        last_seen_at=at,
        received_bytes=0,
        node_id=NodeId("n1"),
    )
    hashless = SharingPeriod(
        file=_FILE,
        source=None,
        source_name="http://emule-project.net",
        role=queued,
        server=None,
        connectable=None,
        first_seen_at=at,
        last_seen_at=at,
        received_bytes=0,
        node_id=NodeId("n1"),
    )
    page = await _file_page(replace(_FILE_DESCRIPTION, sharing_periods=(unnamed, hashless)))
    name = '<a href="/sources/name?source_name=http%3A%2F%2Femule-project.net">http://emule-project.net</a>'
    stamp = "2026-10-13 20:00:00Z"
    assert (
        _row("unknown", _SOURCE_LINK, "queued", "unknown", "yes", stamp, stamp, "", "", "n1")
        in page
    )
    assert _row(name, "unknown", "queued", "unknown", "unknown", stamp, stamp, "", "", "n1") in page


@pytest.mark.asyncio
async def test_file_page_without_a_source_in_its_interval_says_so() -> None:
    assert '<td colspan="10">No source read in this interval.</td>' in await _file_page()


# ---------------------------------------------------------------------------
# The sources list (stage 4 spec, D13)
# ---------------------------------------------------------------------------

_OTHER = "9c0d" * 8
_KNOWN_SOURCE = KnownSource(
    source=_SOURCE,
    source_name="AnimuseeFMR",
    latest_seen_at=datetime(2026, 10, 13, 20, 0, 30, tzinfo=UTC),
    file_count=1,
)
# One source on a list counting two.
_TWO_SOURCES = SourceListing(
    known_sources=(_KNOWN_SOURCE,), page=1, has_next_page=False, source_count=2
)


async def _sources_page(app: Starlette, *, url: str) -> str:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(url)
    assert resp.status_code == 200
    return re.sub(r">\s+<", "><", resp.text)


async def _source_listing_page(
    url: str, *, source_listing: SourceListing = _TWO_SOURCES
) -> tuple[str, ListSourcesCall]:
    """The sources page rendered from ``source_listing``, and its call."""
    list_sources_use_case = FakeListSourcesUseCase(source_listing)
    page = await _sources_page(_app_on_fakes(list_sources_use_case=list_sources_use_case), url=url)
    (call,) = list_sources_use_case.calls
    return page, call


@pytest.mark.asyncio
async def test_sources_lists_each_source_with_its_links_latest_seen_and_files() -> None:
    page, call = await _source_listing_page("/sources")
    assert call == ListSourcesCall(search_text=None, page=1)
    name = '<a href="/sources/name?source_name=AnimuseeFMR">AnimuseeFMR</a>'
    assert _row(name, _SOURCE_LINK, "2026-10-13 20:00:30Z", "1") in page
    assert "Sources recorded: 2." in page
    assert (
        '<input type="search" name="search" value="" placeholder="Search name or user hash">'
        in page
    )


@pytest.mark.asyncio
async def test_sources_search_keeps_its_text_and_counts_its_matches() -> None:
    listing = SourceListing(
        known_sources=(_KNOWN_SOURCE,), page=1, has_next_page=False, source_count=1
    )
    page, call = await _source_listing_page("/sources?search=+shinob+", source_listing=listing)
    assert call == ListSourcesCall(search_text="shinob", page=1)
    assert "Sources matching the search: 1." in page
    assert 'name="search" value="shinob"' in page


@pytest.mark.asyncio
async def test_sources_ignore_the_4x_search_key() -> None:
    page, call = await _source_listing_page("/sources?q=shinob")
    assert call == ListSourcesCall(search_text=None, page=1)
    assert "Sources recorded: 2." in page


@pytest.mark.asyncio
async def test_sources_without_a_source_says_so() -> None:
    page, call = await _source_listing_page(
        "/sources?page=nope",
        source_listing=SourceListing(known_sources=(), page=1, has_next_page=False, source_count=0),
    )
    assert call == ListSourcesCall(search_text=None, page=1)
    assert '<td colspan="4">No source found.</td>' in page
    assert "<span>Page 1</span>" in page


@pytest.mark.asyncio
async def test_sources_pages_keep_the_search() -> None:
    full = SourceListing(
        known_sources=(_KNOWN_SOURCE,), page=1, has_next_page=True, source_count=51
    )
    first, _ = await _source_listing_page("/sources?search=FMR", source_listing=full)
    second, call = await _source_listing_page(
        "/sources?search=FMR&page=2", source_listing=replace(_TWO_SOURCES, page=2)
    )
    assert call == ListSourcesCall(search_text="FMR", page=2)
    assert 'href="/sources?search=FMR&amp;page=2"' in first
    assert 'href="/sources?search=FMR&amp;page=1"' in second
    assert "Next →" not in second
    assert second.count("<tr><td>") == 1


@pytest.mark.asyncio
async def test_sources_past_the_largest_offset_show_the_first_page_their_listing_read() -> None:
    page, call = await _source_listing_page(
        f"/sources?search=FMR&page={10**20}",
        source_listing=replace(_TWO_SOURCES, page=1, has_next_page=True),
    )
    assert call == ListSourcesCall(search_text="FMR", page=10**20)
    assert "<span>Page 1</span>" in page
    assert '<a href="/sources?search=FMR&amp;page=2">Next →</a>' in page
    assert "Previous" not in page


@pytest.mark.asyncio
async def test_sources_list_a_source_without_a_name_as_unknown_unlinked() -> None:
    listing = SourceListing(
        known_sources=(replace(_KNOWN_SOURCE, source_name=None),),
        page=1,
        has_next_page=False,
        source_count=1,
    )
    page, _ = await _source_listing_page("/sources", source_listing=listing)
    assert _row("unknown", _SOURCE_LINK, "2026-10-13 20:00:30Z", "1") in page


# ---------------------------------------------------------------------------
# The page of a source and the page of a name (stage 4 spec, D13)
# ---------------------------------------------------------------------------

_USER_PAGE = f"/sources/{_SOURCE.source_id.hex()}"
_NAME_PAGE = "/sources/name?source_name=AnimuseeFMR"
_NAME_LINK = '<a href="/sources/name?source_name=AnimuseeFMR">AnimuseeFMR</a>'
_OTHER_SOURCE = SourceKey(network=Network.ED2K, native_id=_OTHER)
_OTHER_FILE = FileKey(network=Network.ED2K, native_id="c" * 32)
_OTHER_FILE_LINK = f'<a href="/files/{_OTHER_FILE.file_id.hex()}">keroro_s2e62b_vf.avi</a>'
_8PM = datetime(2026, 10, 13, 20, tzinfo=UTC)
_8PM_30 = _8PM + timedelta(seconds=30)
_SOURCE_UNDER_NAME = SourceUnderName(
    source=_SOURCE, source_name="AnimuseeFMR", latest_seen_at=_8PM_30, file_count=2
)
# _USER as AnimuseeFMR, on _FILE, then on _OTHER_FILE.
_SOURCE_DESCRIPTION = SourceDescription(
    source_history=SourceHistory(
        source=_SOURCE,
        source_under_names=(_SOURCE_UNDER_NAME,),
        sharing_periods=(
            SharingPeriod(
                file=_FILE,
                source=_SOURCE,
                source_name="AnimuseeFMR",
                role=SourceRole.QUEUED,
                server=None,
                connectable=None,
                first_seen_at=_8PM,
                last_seen_at=_8PM_30,
                received_bytes=0,
                node_id=NodeId("n1"),
            ),
            SharingPeriod(
                file=_OTHER_FILE,
                source=_SOURCE,
                source_name="AnimuseeFMR",
                role=SourceRole.STANDBY,
                server=None,
                connectable=None,
                first_seen_at=_8PM,
                last_seen_at=_8PM,
                received_bytes=0,
                node_id=NodeId("n1"),
            ),
        ),
        best_filename_by_file={
            _FILE: "keroro_s2e62a_vf.avi",
            _OTHER_FILE: "keroro_s2e62b_vf.avi",
        },
    ),
    page=1,
    has_next_page=False,
    interval=_WEEK,
    now=_WALL_CLOCK.now(),
)
# AnimuseeFMR on _USER and on _OTHER, and once without a user hash on _OTHER_FILE.
_SOURCE_NAME_DESCRIPTION = SourceNameDescription(
    source_name_history=SourceNameHistory(
        source_name="AnimuseeFMR",
        sources_under_name=(
            _SOURCE_UNDER_NAME,
            SourceUnderName(
                source=_OTHER_SOURCE, source_name="AnimuseeFMR", latest_seen_at=_8PM, file_count=1
            ),
        ),
        sharing_periods=(
            SharingPeriod(
                file=_OTHER_FILE,
                source=None,
                source_name="AnimuseeFMR",
                role=SourceRole.STANDBY,
                server=None,
                connectable=None,
                first_seen_at=_8PM,
                last_seen_at=_8PM,
                received_bytes=0,
                node_id=NodeId("n1"),
            ),
        ),
        best_filename_by_file={_OTHER_FILE: "keroro_s2e62b_vf.avi"},
    ),
    page=1,
    has_next_page=False,
    interval=_WEEK,
    now=_WALL_CLOCK.now(),
)


def _hash_link(source: SourceKey) -> str:
    return f'<a href="/sources/{source.source_id.hex()}">{source.native_id[:8]}…</a>'


async def _source_response(
    url: str, *, source_description: SourceDescription | None = _SOURCE_DESCRIPTION
) -> tuple[Response, list[DescribeSourceCall]]:
    """The source page's response, rendered from ``source_description``, and its calls."""
    describe_source_use_case = FakeDescribeSourceUseCase(source_description)
    app = _app_on_fakes(describe_source_use_case=describe_source_use_case)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(url)
    return response, describe_source_use_case.calls


async def _source_name_response(
    url: str, *, source_name_description: SourceNameDescription | None = _SOURCE_NAME_DESCRIPTION
) -> tuple[Response, list[DescribeSourceNameCall]]:
    """The name page's response, rendered from ``source_name_description``, and its calls."""
    describe_source_name_use_case = FakeDescribeSourceNameUseCase(source_name_description)
    app = _app_on_fakes(describe_source_name_use_case=describe_source_name_use_case)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(url)
    return response, describe_source_name_use_case.calls


async def _source_page(source_description: SourceDescription = _SOURCE_DESCRIPTION) -> str:
    app = _app_on_fakes(describe_source_use_case=FakeDescribeSourceUseCase(source_description))
    return await _sources_page(app, url=_USER_PAGE)


async def _source_name_page(
    source_name_description: SourceNameDescription = _SOURCE_NAME_DESCRIPTION,
) -> str:
    app = _app_on_fakes(
        describe_source_name_use_case=FakeDescribeSourceNameUseCase(source_name_description)
    )
    return await _sources_page(app, url=_NAME_PAGE)


# A page and an interval's ends as a query names them, then as the route asks for them.
_PAGE_AND_ENDS = pytest.mark.parametrize(
    ("query", "page", "requested_since", "requested_until"),
    [
        ("", 1, None, None),
        ("page=3", 3, None, None),
        ("page=0", 1, None, None),
        ("page=nope", 1, None, None),
        (
            "from=2026-10-14+19%3A00%3A00Z&to=2026-10-14+20%3A00%3A00Z",
            1,
            datetime(2026, 10, 14, 19, tzinfo=UTC),
            datetime(2026, 10, 14, 20, tzinfo=UTC),
        ),
        (
            "from=2026-10-08T00%3A00%3A00&to=2026-10-11T00%3A00%3A00&page=2",
            2,
            datetime(2026, 10, 8, tzinfo=UTC),
            datetime(2026, 10, 11, tzinfo=UTC),
        ),
        (
            "from=2026-10-11+00%3A00%3A00Z&to=2026-10-08+00%3A00%3A00Z",
            1,
            datetime(2026, 10, 11, tzinfo=UTC),
            datetime(2026, 10, 8, tzinfo=UTC),
        ),
        ("from=yesterday&to=2026-10-11+00%3A00%3A00Z", 1, None, datetime(2026, 10, 11, tzinfo=UTC)),
    ],
    ids=["none", "page", "page-zero", "page-nan", "preset", "custom", "inverted", "malformed"],
)


@_PAGE_AND_ENDS
@pytest.mark.asyncio
async def test_source_page_asks_for_its_source_on_the_page_and_the_ends_its_query_names(
    *, query: str, page: int, requested_since: datetime | None, requested_until: datetime | None
) -> None:
    # The service resolves the interval: an inverted or a malformed end reaches it as read.
    response, calls = await _source_response(f"{_USER_PAGE}?{query}")
    assert response.status_code == 200
    assert calls == [
        DescribeSourceCall(
            source_id=_SOURCE.source_id,
            page=page,
            requested_since=requested_since,
            requested_until=requested_until,
        )
    ]


@_PAGE_AND_ENDS
@pytest.mark.asyncio
async def test_name_page_asks_for_its_name_on_the_page_and_the_ends_its_query_names(
    *, query: str, page: int, requested_since: datetime | None, requested_until: datetime | None
) -> None:
    response, calls = await _source_name_response(f"{_NAME_PAGE}&{query}")
    assert response.status_code == 200
    assert calls == [
        DescribeSourceNameCall(
            source_name="AnimuseeFMR",
            page=page,
            requested_since=requested_since,
            requested_until=requested_until,
        )
    ]


@pytest.mark.asyncio
async def test_name_page_asks_for_its_name_as_the_query_encodes_it() -> None:
    _, calls = await _source_name_response(
        "/sources/name?source_name=http%3A%2F%2Femule-project.net+%26+co"
    )
    assert calls == [
        DescribeSourceNameCall(
            source_name="http://emule-project.net & co",
            page=1,
            requested_since=None,
            requested_until=None,
        )
    ]


@pytest.mark.asyncio
async def test_source_page_of_a_source_never_recorded_is_a_styled_404() -> None:
    response, calls = await _source_response(f"/sources/{'0' * 32}", source_description=None)
    assert response.status_code == 404
    assert "not found" in response.text.lower()
    assert calls == [
        DescribeSourceCall(
            source_id=SourceId(bytes(16)), page=1, requested_since=None, requested_until=None
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "malformed",
    ["zz", _SOURCE.source_id.hex().upper(), _SOURCE.source_id.hex()[:31], " " * 32],
)
async def test_source_page_of_a_malformed_source_id_is_a_404_that_asks_for_nothing(
    malformed: str,
) -> None:
    response, calls = await _source_response(f"/sources/{malformed}")
    assert response.status_code == 404
    assert calls == []


@pytest.mark.asyncio
async def test_name_page_of_a_name_never_recorded_is_a_styled_404() -> None:
    response, calls = await _source_name_response(
        "/sources/name?source_name=nobody", source_name_description=None
    )
    assert response.status_code == 404
    assert "not found" in response.text.lower()
    assert calls == [
        DescribeSourceNameCall(
            source_name="nobody", page=1, requested_since=None, requested_until=None
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url", ["/sources/name", "/sources/name?name=AnimuseeFMR"], ids=["none", "4x-key"]
)
async def test_name_page_without_a_source_name_is_a_404_that_asks_for_nothing(url: str) -> None:
    response, calls = await _source_name_response(url)
    assert response.status_code == 404
    assert calls == []


@pytest.mark.asyncio
async def test_source_page_shows_its_hash_its_names_and_its_periods() -> None:
    page = await _source_page()
    file = f'<a href="/files/{_FILE.file_id.hex()}">keroro_s2e62a_vf.avi</a>'
    first, last = "2026-10-13 20:00:00Z", "2026-10-13 20:00:30Z"
    assert f"<title>Source {_USER} · p2pwatch</title>" in page
    assert f"<dd>ed2k</dd><dt>User hash</dt><dd>{_USER}</dd>" in page
    assert "<th>Server</th>" in page
    assert "<th>Connectable</th>" in page
    assert _row(_NAME_LINK, last, "2") in page
    assert _row(file, _NAME_LINK, "queued", "unknown", "unknown", first, last, "", "", "n1") in page
    other_file = _row(
        _OTHER_FILE_LINK, _NAME_LINK, "standby", "unknown", "unknown", first, first, "", "", "n1"
    )
    assert 0 < page.index(file) < page.index(other_file)
    assert "Next →" not in page


@pytest.mark.asyncio
async def test_a_source_without_a_name_reads_unknown_unlinked_on_its_page() -> None:
    period = SharingPeriod(
        file=_FILE,
        source=_SOURCE,
        source_name=None,
        role=SourceRole.QUEUED,
        server=None,
        connectable=None,
        first_seen_at=_8PM,
        last_seen_at=_8PM,
        received_bytes=0,
        node_id=NodeId("n1"),
    )
    history = SourceHistory(
        source=_SOURCE,
        source_under_names=(),
        sharing_periods=(period,),
        best_filename_by_file={_FILE: "keroro_s2e62a_vf.avi"},
    )
    page = await _source_page(replace(_SOURCE_DESCRIPTION, source_history=history))
    file = f'<a href="/files/{_FILE.file_id.hex()}">keroro_s2e62a_vf.avi</a>'
    stamp = "2026-10-13 20:00:00Z"
    assert _row(file, "unknown", "queued", "unknown", "unknown", stamp, stamp, "", "", "n1") in page


@pytest.mark.asyncio
async def test_name_page_lists_the_hashes_that_carried_it_and_its_periods_without_one() -> None:
    page = await _source_name_page()
    stamp = "2026-10-13 20:00:00Z"
    assert "<dd>AnimuseeFMR</dd>" in page
    assert "<th>Server</th>" in page
    assert "<th>Connectable</th>" in page
    assert _row(_hash_link(_SOURCE), "2026-10-13 20:00:30Z", "2") in page
    assert _row(_hash_link(_OTHER_SOURCE), stamp, "1") in page
    assert (
        _row(_OTHER_FILE_LINK, "standby", "unknown", "unknown", stamp, stamp, "", "", "n1") in page
    )
    assert "Next →" not in page


@pytest.mark.asyncio
async def test_source_and_name_pages_with_nothing_read_say_so() -> None:
    source_page = await _source_page(
        replace(
            _SOURCE_DESCRIPTION,
            source_history=SourceHistory(
                source=_SOURCE, source_under_names=(), sharing_periods=(), best_filename_by_file={}
            ),
        )
    )
    name_page = await _source_name_page(
        replace(
            _SOURCE_NAME_DESCRIPTION,
            source_name_history=SourceNameHistory(
                source_name="AnimuseeFMR",
                sources_under_name=(),
                sharing_periods=(),
                best_filename_by_file={},
            ),
        )
    )
    assert '<td colspan="3">No name on this page.</td>' in source_page
    assert '<td colspan="10">No period in this interval.</td>' in source_page
    assert '<td colspan="3">No user hash on this page.</td>' in name_page
    assert '<td colspan="9">No period in this interval.</td>' in name_page


@pytest.mark.asyncio
async def test_file_page_without_a_decision_says_so() -> None:
    page = await _file_page(replace(_FILE_DESCRIPTION, file_history=_history(decisions=())))
    assert "<p>No matching decision.</p>" in page
    assert "<p>No explanation available.</p>" in page
    assert "ed2k://" in page


@pytest.mark.asyncio
async def test_file_page_with_a_decision_but_no_explanation_says_so() -> None:
    # The explainer has none for a target the current config does not know.
    unknown = replace(
        _DECISION,
        decision=DecisionRecord(
            target_id=TargetId("S9E999Z"), rule_name="catalog", tier=DecisionTier.CATALOG
        ),
    )
    page = await _file_page(replace(_FILE_DESCRIPTION, file_history=_history(decisions=(unknown,))))
    assert "<dt>Target</dt><dd>S9E999Z</dd>" in page
    assert "<p>No explanation available.</p>" in page


@pytest.mark.asyncio
async def test_target_page_asks_for_every_file_of_its_target_on_one_page() -> None:
    """/targets/{target_id}: a shortcut to /files filtered on it, matched or not."""
    _, call = await _files_page("/targets/062A?page=2&sort=size&tier=notify")
    assert call == replace(_DEFAULT_CALL, target_id="062A", matched_only=False)


@pytest.mark.asyncio
async def test_target_page_has_no_summary_line() -> None:
    """/targets/{id} shares files.html, but the matched/all summary is meaningless on a
    target-scoped page: the summary line and its toggle must not render there."""
    text, _ = await _files_page("/targets/062A")
    assert "files-summary" not in text
    assert "Showing matched files only" not in text
    assert "Show all catalogued files" not in text


@pytest.mark.asyncio
async def test_node_page_shows_the_node_id() -> None:
    assert "<dd>node-test-001</dd>" in await _page(_app_on_fakes(), url="/node")


@pytest.mark.asyncio
async def test_files_non_numeric_page_defaults_to_1() -> None:
    _, call = await _files_page("/files?page=abc")
    assert call == _DEFAULT_CALL


@pytest.mark.asyncio
async def test_file_page_says_when_no_observation_falls_in_the_interval() -> None:
    page = await _file_page(replace(_FILE_DESCRIPTION, file_history=_history(observations=())))
    assert '<td colspan="4">No observation in this interval.</td>' in page


@pytest.mark.asyncio
async def test_base_nav_uses_singular_node_href(
    populated_app: tuple[Starlette, str],
) -> None:
    """The base nav contains href="/node" (singular) and NOT href="/nodes"."""
    app, _ = populated_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/")
    assert resp.status_code == 200
    assert 'href="/node"' in resp.text
    assert 'href="/nodes"' not in resp.text


_DOWNLOAD = TrackedDownload(
    file=FileKey(network=Network.ED2K, native_id=TEST_HASH),
    target_id=TargetId("062A"),
    state=DownloadState.DOWNLOADING,
    queued_at=datetime(2026, 10, 10, tzinfo=UTC),
    completed_at=None,
    bytes_done=None,
    latest_progress_at=None,
    waiting_reason=None,
    failure_reason=None,
)


async def _node_page(node_state: NodeState) -> str:
    return await _page(_app_on_fakes(node_state=node_state), url="/node")


@pytest.mark.asyncio
async def test_node_page_shows_each_backoff_and_its_planned_retry_in_utc() -> None:
    started_at = datetime(2026, 6, 12, 10, tzinfo=UTC)
    backoff_state_by_key = {
        BackoffKey(client_name=ClientName("amuled"), channel=None): BackoffState(
            attempts=3, started_at=started_at, delay=timedelta(seconds=120)
        ),
        BackoffKey(client_name=ClientName("amuled"), channel=Channel("kad")): BackoffState(
            attempts=1, started_at=started_at, delay=timedelta(seconds=2.5)
        ),
    }
    before = await _node_page(_NODE_STATE)
    after = await _node_page(replace(_NODE_STATE, backoff_state_by_key=backoff_state_by_key))
    assert "No backoff." in before
    cells = re.findall(r"<td>([^<]*)</td>", after)
    assert cells == [
        *("amuled", "whole client", "3", "2026-06-12T10:02:00.000000+00:00"),
        *("amuled", "kad", "1", "2026-06-12T10:00:02.500000+00:00"),
    ]


@pytest.mark.asyncio
async def test_node_page_names_a_download_by_its_native_id() -> None:
    text = await _node_page(replace(_NODE_STATE, downloads=(_DOWNLOAD,)))
    assert f"<td>{TEST_HASH}</td>" in text


@pytest.mark.asyncio
async def test_node_page_shows_a_downloads_lifecycle() -> None:
    download = replace(
        _DOWNLOAD,
        state=DownloadState.FAILED,
        latest_progress_at=datetime(2026, 10, 11, tzinfo=UTC),
        waiting_reason=WaitingReason.LOCAL_PROCESSING,
        failure_reason=FailureReason.ERROR,
    )
    text = await _node_page(replace(_NODE_STATE, downloads=(download,)))
    assert "<td>2026-10-11T00:00:00.000000+00:00</td>" in text
    assert "<td>local_processing</td>" in text
    assert "<td>error</td>" in text
    assert "None" not in text  # an unknown value shows blank


async def _alert_cells(*open_alerts: OpenAlert) -> list[str]:
    """The cells of /node's alerts, the node tracking no download and no backoff."""
    page = await _page(_app_on_fakes(open_alerts=open_alerts), url="/node")
    return re.findall(r"<td>([^<]*)</td>", page)


@pytest.mark.asyncio
async def test_node_page_lists_each_alert_open_in_its_two_lines_since_its_opening_in_utc() -> None:
    assert await _alert_cells(UNREACHABLE, WORK_BUGS) == [
        *("amuled unreachable for 2 min", "impact: no search, no download"),
        "2026-06-12T14:02:00.000000+00:00",
        "status reading amuled: a bug at each of its latest 3 iterations",
        "cause: see this job&#39;s lines in the log",  # autoescaped
        "2026-06-12T14:17:30.000000+00:00",
    ]


@pytest.mark.asyncio
async def test_node_page_shows_an_alert_whose_opening_relays_no_line_by_its_log_line() -> None:
    amuled, node_id = ClientName("amuled"), NodeId("n1")
    alert = HealthAlert(
        when_failing=ClientUnreachable(client_name=amuled),
        when_healthy_again=ClientUnreachableAlertEnded(client_name=amuled, node_id=node_id),
    )
    open_alert = OpenAlert(alert=alert, opened_at=datetime(2026, 6, 12, 14, 2, tzinfo=UTC))
    assert await _alert_cells(open_alert) == [
        *("amuled unreachable", "", "2026-06-12T14:02:00.000000+00:00")
    ]


@pytest.mark.asyncio
async def test_node_page_says_when_no_alert_is_open() -> None:
    page = await _page(_app_on_fakes(), url="/node")
    assert '<td colspan="3">No alert open.</td>' in page


@pytest.mark.asyncio
async def test_node_page_shows_an_unrecorded_identity_blank() -> None:
    text = await _node_page(replace(_NODE_STATE, node_id=None, created_at=None))
    assert "<dd></dd>" in text
    assert "None" not in text


@pytest.mark.parametrize(
    "template",
    ["{{ missing }}", "{% for item in nav_items %}{{ item.missing }}{% endfor %}"],
    ids=["missing-name", "missing-attribute"],
)
@pytest.mark.asyncio
async def test_a_template_reading_what_its_context_lacks_raises(
    *, template: str, tmp_path: Path
) -> None:
    """A renamed context key or field fails the render instead of printing an empty string."""
    import p2pwatch.adapters.driving.webui

    templates_directory = tmp_path / "templates"
    templates_directory.mkdir()
    (templates_directory / "404.html").write_text(template, encoding="utf-8")
    app = build_app(
        target_segments=_targets(),
        templates_directory=templates_directory,
        static_directory=Path(p2pwatch.adapters.driving.webui.__file__).parent / "static",
        request_shutdown_use_case=_NO_CONTROLS.request_shutdown_use_case,
        retry_download_use_case=_NO_CONTROLS.retry_download_use_case,
        abandon_download_use_case=_NO_CONTROLS.abandon_download_use_case,
        resume_download_use_case=_NO_CONTROLS.resume_download_use_case,
        reads_scope=FakeWebuiReadsScope(
            WebuiReads(
                summarize_crawl_use_case=_SUMMARIZE_CRAWL_USE_CASE,
                describe_node_use_case=_DESCRIBE_NODE_USE_CASE,
                list_files_use_case=_NO_LIST_FILES_USE_CASE,
                describe_file_use_case=_NO_DESCRIBE_FILE_USE_CASE,
                list_sources_use_case=_NO_LIST_SOURCES_USE_CASE,
                describe_source_use_case=_NO_DESCRIBE_SOURCE_USE_CASE,
                describe_source_name_use_case=_NO_DESCRIBE_SOURCE_NAME_USE_CASE,
            )
        ),
        amule_url=_AMULE_URL,
        run_console_query_use_case=_NO_RUN_CONSOLE_QUERY_USE_CASE,
        list_node_metrics_use_case=_NO_LIST_NODE_METRICS_USE_CASE,
        describe_health_use_case=DescribeHealthService(InMemoryOpenAlertStore()),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        with pytest.raises(UndefinedError):
            await client.get("/sources/not-a-hex-id")


class _TemplateRecorder:
    """The app, each template response asked for its template and context through ASGI's debug
    extension, which Starlette answers and httpx's transport does not request."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self.rendered: list[dict[str, Any]] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:  # noqa: PLR0917
        record = _DebugRecordingSend(rendered=self.rendered, send=send)
        await self._app({**scope, "extensions": {"http.response.debug": {}}}, receive, record)


@dataclass(frozen=True, kw_only=True)
class _DebugRecordingSend:
    """``send``, a debug message's template and context kept in ``rendered`` instead."""

    rendered: list[dict[str, Any]]
    send: Send

    async def __call__(self, message: Message) -> None:
        if message["type"] == "http.response.debug":
            self.rendered.append(message["info"])
        else:
            await self.send(message)


def _template_reads(loader: FileSystemLoader, *, name: str) -> set[str]:
    """The context names a template reads, with those of the templates it extends or includes."""
    env = Environment(loader=loader)
    tree = env.parse(loader.get_source(env, name)[0])
    reads = set(meta.find_undeclared_variables(tree))
    for parent in meta.find_referenced_templates(tree):
        reads |= _template_reads(loader, name=str(parent))
    return reads


@pytest.mark.parametrize(
    "url",
    [
        "/",
        "/files",
        "/files/{file_id_hex}",
        "/files/not-a-hex-id",
        "/sources",
        _USER_PAGE,
        "/sources/name?source_name=AnimuseeFMR",
        "/targets/062A",
        "/node",
        "/console",
    ],
)
@pytest.mark.asyncio
async def test_each_page_passes_its_template_only_what_it_reads(
    *, populated_app: tuple[Starlette, str], url: str
) -> None:
    """A context key no template reads is a stale name, which strict templates cannot see."""
    import p2pwatch.adapters.driving.webui

    app, hash_ = populated_app
    recorder = _TemplateRecorder(app)
    async with AsyncClient(transport=ASGITransport(app=recorder), base_url="http://test") as client:
        await client.get(url.format(file_id_hex=_FILE.file_id.hex()))
    (rendered,) = recorder.rendered
    loader = FileSystemLoader(Path(p2pwatch.adapters.driving.webui.__file__).parent / "templates")
    passed = set(rendered["context"]) - {"request"}
    assert passed == _template_reads(loader, name=rendered["template"].name)


@pytest.mark.asyncio
async def test_empty_filter_param_does_not_silently_zero_results() -> None:
    # webui-security#0 regression (filters): ``?target_id=`` (empty, common with a <select>
    # that has an empty option) must be treated as "no filter", not as ``target_id = ''`` which
    # matches 0 results with no message.
    _, call = await _files_page("/files?target_id=&tier=&search=")
    assert call == _DEFAULT_CALL


@pytest.mark.asyncio
async def test_unknown_tier_filter_is_ignored_and_lists_every_file() -> None:
    # As an unknown ``sort`` or ``direction`` falls back to its default.
    _, call = await _files_page("/files?tier=bogus")
    assert call == _DEFAULT_CALL


@pytest.mark.asyncio
async def test_tier_filter_reaches_the_use_case_as_the_type() -> None:
    _, call = await _files_page("/files?tier=notify")
    assert call.tier is DecisionTier.NOTIFY


@pytest.mark.asyncio
async def test_page_zero_is_clamped_to_first_page() -> None:
    # webui-security#2 regression: ``?page=0`` → OFFSET=-50 (SQLite returned page 1 by
    # luck). Now ``max(1, page)`` clamps.
    text, call = await _files_page("/files?page=0")
    assert call == _DEFAULT_CALL
    assert "<span>Page 1</span>" in text


@pytest.mark.asyncio
async def test_security_headers_are_set_on_every_response(
    populated_app: tuple[Starlette, str],
) -> None:
    # webui-security#3: CSP + X-Content-Type-Options + Referrer-Policy set by middleware.
    app, _ = populated_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/files")
    assert resp.headers["Content-Security-Policy"] == "default-src 'self'"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.asyncio
async def test_files_page_shows_pagination_navigation() -> None:
    # webui-security#1: a "Next →" link when the listing has a next page.
    first, _ = await _files_page(
        "/files?search=x", file_listing=replace(_listing(), has_next_page=True)
    )
    second, call = await _files_page(
        "/files?search=x&page=2",
        file_listing=replace(_one_file(_decision(TargetId("062A"), tier="catalog")), page=2),
    )
    assert call == replace(_DEFAULT_CALL, search_text="x", page=2)
    assert '<a href="/files?search=x&amp;page=2">Next →</a>' in first
    assert "Previous" not in first
    assert '<a href="/files?search=x&amp;page=1">← Previous</a>' in second
    assert "Next" not in second


@pytest.mark.asyncio
async def test_files_past_the_largest_offset_show_the_first_page_their_listing_read() -> None:
    text, call = await _files_page(
        f"/files?search=x&page={10**20}",
        file_listing=replace(_listing(), page=1, has_next_page=True),
    )
    assert call == replace(_DEFAULT_CALL, search_text="x", page=10**20)
    assert "<span>Page 1</span>" in text
    assert '<a href="/files?search=x&amp;page=2">Next →</a>' in text
    assert "Previous" not in text


@pytest.mark.asyncio
async def test_hostile_filename_is_escaped_in_ed2k_link() -> None:
    # webui-security#0 regression: a hostile ``|`` in the name must be percent-encoded
    # (%7C). Without this escaping, the link would have 6 ``|`` (instead of 5 structural
    # separators) and size/hash would be shifted → unusable file / pointing elsewhere.
    reported_file = replace(_OBSERVATION.reported_file, filename="weird|name.avi")
    hostile = replace(_OBSERVATION, reported_file=reported_file)
    text = await _file_page(
        replace(_FILE_DESCRIPTION, file_history=_history(latest_observation=hostile))
    )
    # The link in the response must contain %7C (and NOT a raw ``|`` in the middle of the name).
    assert "%7C" in text
    # We extract the first occurrence of ``ed2k://`` up to the next whitespace/`"` to
    # verify it has EXACTLY 5 ``|`` (the 5 structural separators of the canonical link).
    start = text.index("ed2k://")
    end = start
    while end < len(text) and text[end] not in ('"', "<", " ", "\n"):
        end += 1
    link = text[start:end]
    assert link.count("|") == 5


# ---------------------------------------------------------------------------
# Unit tests · _resolve_target_display / _catalog_entry_view_models (Task 3 resolution rule)
# ---------------------------------------------------------------------------

_SEGMENT_062A = TargetSegment(
    season=2, seasonal_number=11, absolute_number=62, letter="a", title="La Grenouille Cosmique"
)
_SEGMENT_062B = TargetSegment(
    season=2, seasonal_number=11, absolute_number=62, letter="b", title="Duel Contre Giroro"
)
_SEGMENT_BY_ID = {_SEGMENT_062A.target_id: _SEGMENT_062A}
_SEGMENTS_AB = {s.target_id: s for s in (_SEGMENT_062A, _SEGMENT_062B)}


def _catalog_entry(
    *,
    decisions: tuple[DecisionRecord, ...],
    observed_at: datetime = datetime(2024, 1, 1, tzinfo=UTC),
) -> CatalogEntry:
    reported_file = ReportedFile(
        file=FileKey(network=Network.ED2K, native_id=TEST_HASH),
        filename="f.avi",
        size_bytes=1024,
        source_count=1,
        keyword=Keyword("keroro"),
    )
    return CatalogEntry(
        file=reported_file.file,
        latest_observation=FileObservation(
            reported_file=reported_file, observed_at=observed_at, node_id=NodeId("n1")
        ),
        decisions=decisions,
    )


def _decision(target_id: TargetId, *, tier: str) -> DecisionRecord:
    return DecisionRecord(target_id=target_id, rule_name="rule", tier=DecisionTier(tier))


def test_resolve_target_display_empty_decisions_is_empty_list() -> None:
    assert _resolve_target_display(_catalog_entry(decisions=()), segment_by_id=_SEGMENT_BY_ID) == []


def test_resolve_target_display_catalog_decision_is_unidentified() -> None:
    catalog_entry = _catalog_entry(
        decisions=(_decision(target_id=TargetId("062A"), tier="catalog"),)
    )
    assert _resolve_target_display(catalog_entry, segment_by_id=_SEGMENT_BY_ID) == [
        ("unidentified", "·")
    ]


def test_resolve_target_display_resolvable_id_joins_seasonal_locator_and_title() -> None:
    catalog_entry = _catalog_entry(
        decisions=(_decision(target_id=TargetId("062A"), tier="download"),)
    )
    assert _resolve_target_display(catalog_entry, segment_by_id=_SEGMENT_BY_ID) == [
        ("062A / S02E11A", "La Grenouille Cosmique")
    ]


def test_resolve_target_display_unknown_id_falls_back_to_raw_id() -> None:
    catalog_entry = _catalog_entry(
        decisions=(_decision(target_id=TargetId("999Z"), tier="download"),)
    )
    assert _resolve_target_display(catalog_entry, segment_by_id=_SEGMENT_BY_ID) == [("999Z", "·")]


def test_resolve_target_display_two_segments_returns_a_pair_each() -> None:
    catalog_entry = _catalog_entry(
        decisions=(
            _decision(TargetId("062A"), tier="download"),
            _decision(TargetId("062B"), tier="download"),
        )
    )
    assert _resolve_target_display(catalog_entry, segment_by_id=_SEGMENTS_AB) == [
        ("062A / S02E11A", "La Grenouille Cosmique"),
        ("062B / S02E11B", "Duel Contre Giroro"),
    ]


def test_catalog_entry_view_models_empty_decisions_all_dashes() -> None:
    [view_model] = _catalog_entry_view_models(
        [_catalog_entry(decisions=())], segment_by_id=_SEGMENTS_AB
    )
    assert view_model.decision_cells == ()
    assert view_model.tier_display == "·"


def test_catalog_entry_view_models_two_segments_aggregate_cells_shared_tier() -> None:
    catalog_entry = _catalog_entry(
        decisions=(
            _decision(TargetId("062A"), tier="download"),
            _decision(TargetId("062B"), tier="download"),
        )
    )
    [view_model] = _catalog_entry_view_models([catalog_entry], segment_by_id=_SEGMENTS_AB)
    assert view_model.decision_cells == (
        DecisionCellViewModel(target="062A / S02E11A", title="La Grenouille Cosmique"),
        DecisionCellViewModel(target="062B / S02E11B", title="Duel Contre Giroro"),
    )
    assert view_model.tier_display == "download"


def test_catalog_entry_view_models_two_segments_differing_tiers_lists_per_target() -> None:
    catalog_entry = _catalog_entry(
        decisions=(
            _decision(TargetId("062A"), tier="download"),
            _decision(TargetId("062B"), tier="notify"),
        )
    )
    [view_model] = _catalog_entry_view_models([catalog_entry], segment_by_id=_SEGMENTS_AB)
    assert view_model.tier_display == "062A: download · 062B: notify"


def test_catalog_entry_view_models_hold_the_size_and_latest_seen_texts() -> None:
    catalog_entry = _catalog_entry(
        decisions=(), observed_at=datetime(2026, 7, 3, 23, 45, 24, 104990, tzinfo=UTC)
    )
    [view_model] = _catalog_entry_view_models([catalog_entry], segment_by_id=_SEGMENTS_AB)
    assert view_model.size_display == "1 KB"
    assert view_model.latest_seen_display == "2026-07-03 23:45Z"


def test_catalog_entry_view_models_shows_the_latest_filename_and_source_count() -> None:
    [view_model] = _catalog_entry_view_models(
        [_catalog_entry(decisions=())], segment_by_id=_SEGMENTS_AB
    )
    assert (view_model.filename, view_model.sources_display) == ("f.avi", "1")


# ---------------------------------------------------------------------------
# HTTP-level tests · the resolution rule end-to-end through both routes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_files_catalog_tier_shows_unidentified() -> None:
    """A tier=catalog decision → the /files list must show "unidentified", not the resolved
    id/title."""
    text, _ = await _files_page(
        "/files", file_listing=_one_file(_decision(TargetId("062A"), tier="catalog"))
    )
    assert TEST_HASH[:8] in text
    # Scoped to the table cell (not the static tier legend, which also mentions the word).
    assert '<div class="cell-line">unidentified</div>' in text
    assert "La Grenouille Cosmique" not in text


@pytest.mark.asyncio
async def test_files_resolvable_target_shows_seasonal_locator_and_title() -> None:
    text, _ = await _files_page(
        "/files", file_listing=_one_file(_decision(TargetId("062A"), tier="download"))
    )
    assert "062A / S02E11A" in text
    assert "La Grenouille Cosmique" in text


@pytest.mark.asyncio
async def test_files_table_is_scroll_wrapped_and_name_has_full_title() -> None:
    """The table is wrapped for horizontal scroll on narrow desktop widths, and the (possibly
    truncated) filename keeps its full text in a title= tooltip."""
    text, _ = await _files_page("/files")
    assert '<div class="files-scroll">' in text
    assert 'class="cell-name" title="f.avi"' in text


@pytest.mark.asyncio
async def test_files_unknown_target_shows_raw_id_and_dash_title() -> None:
    text, _ = await _files_page(
        "/files", file_listing=_one_file(_decision(TargetId("999Z"), tier="download"))
    )
    assert "999Z" in text
    # The static tier legend also mentions the word "unidentified": scope to the cell.
    assert '<div class="cell-line">unidentified</div>' not in text
    assert "La Grenouille Cosmique" not in text


@pytest.mark.asyncio
async def test_files_no_decision_shows_dashes() -> None:
    """No decision at all → target and title both render as "·" cells, never an
    "unidentified" cell value."""
    text, _ = await _files_page("/files?show_unmatched=1", file_listing=_one_file())
    assert TEST_HASH[:8] in text
    # The Target header tooltip also mentions "unidentified": scope to the cell so we
    # assert on the row value, not the static legend text.
    assert '<div class="cell-line">unidentified</div>' not in text
    assert "La Grenouille Cosmique" not in text


@pytest.mark.asyncio
async def test_files_tier_header_has_tooltip_and_no_legacy_legend() -> None:
    """The tier meanings now live in a "?" header tooltip on the Tier column, replacing the
    old free-standing <p class="tier-legend"> block."""
    text, _ = await _files_page("/files")
    # The legacy legend block is gone.
    assert 'class="tier-legend"' not in text
    assert "Tier legend" not in text
    # A focusable "?" trigger describes a tooltip that enumerates the three tiers.
    assert 'aria-describedby="tip-tier"' in text
    assert 'id="tip-tier"' in text
    assert 'role="tooltip"' in text
    assert "automatically queued for download" in text
    assert "flagged for manual review" in text


@pytest.mark.asyncio
async def test_files_nonobvious_columns_have_header_tooltips() -> None:
    """The other non-obvious columns (Target, Sources) also carry a "?" header tooltip
    explaining their values."""
    text, _ = await _files_page("/files")
    assert 'id="tip-target"' in text
    assert 'id="tip-sources"' in text
    # A distinctive phrase from each of the two tooltips.
    assert "the episode this file is matched to" in text  # target
    assert "peers" in text  # sources


@pytest.mark.asyncio
async def test_target_page_resolves_title_via_segment_mapping() -> None:
    """/targets/{id} shares _catalog_entry_view_models with /files: confirm WebuiPages.target ALSO
    threads the segment_by_id mapping (both call sites, per the brief)."""
    text, _ = await _files_page(
        "/targets/062A", file_listing=_one_file(_decision(TargetId("062A"), tier="download"))
    )
    assert "062A / S02E11A" in text
    assert "La Grenouille Cosmique" in text


# ---------------------------------------------------------------------------
# Whole-episode end-to-end (Task 4, the multi-target headline behavior):
# one recovered whole-episode file resolves BOTH lost segments, renders as
# ONE <tr> with an aggregated Target/Title/Tier cell, and appears under EACH
# of its targets.
# ---------------------------------------------------------------------------


def _targets_ab() -> tuple[TargetSegment, ...]:
    return targets_from_document(
        yaml.safe_load(
            """\
episodes:
  - season: 3
    seasonal_number: 6
    absolute_number: 72
    segments:
      - letter: a
        title: "Le Defi"
      - letter: b
        title: "Duel Contre Giroro"
"""
        ),
        file_path=_TARGETS_FILE,
    )


@pytest.mark.asyncio
async def test_files_whole_episode_renders_one_row_with_aggregated_targets() -> None:
    listing = _one_file(
        _decision(TargetId("072A"), tier="download"), _decision(TargetId("072B"), tier="download")
    )
    text, _ = await _files_page("/files", file_listing=listing, target_segments=_targets_ab())
    assert text.count(TEST_HASH[:8]) == 1
    assert '<div class="cell-line">072A / S03E06A</div>' in text
    assert '<div class="cell-line">072B / S03E06B</div>' in text
    assert '<div class="cell-line cell-title" title="Le Defi">Le Defi</div>' in text
    assert (
        '<div class="cell-line cell-title" title="Duel Contre Giroro">Duel Contre Giroro</div>'
        in text
    )
    assert "<td>download</td>" in text


# ---------------------------------------------------------------------------
# Dashboard controls and client status (stage 2 D20): each POST dispatches one intent and
# redirects (PRG) to the dashboard, whose ?done banner maps a known code to a message.
# ---------------------------------------------------------------------------


@pytest.fixture
def controls_app() -> tuple[Starlette, _Controls]:
    """App wired with fake controls, for the runtime-control route tests."""
    controls = _Controls()
    return _app_on_fakes(controls=controls), controls


@pytest.mark.asyncio
async def test_dashboard_renders_the_restart_form_alone_and_no_crawl_state(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, _ = controls_app
    text = await _page(app, url="/")
    assert text.count('<form method="post"') == 1
    assert 'action="/controls/restart"' in text
    assert "The crawl is" not in text


@pytest.mark.asyncio
async def test_the_controls_page_and_its_nav_entry_are_gone(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, _ = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/controls")
        dashboard = await client.get("/")
    assert page.status_code == 404
    assert 'href="/controls"' not in dashboard.text


@pytest.mark.asyncio
async def test_dashboard_without_done_shows_no_banner(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, _ = controls_app
    assert "control-banner" not in await _page(app, url="/")


@pytest.mark.asyncio
async def test_dashboard_unknown_done_shows_no_banner(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, _ = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/?done=bogus")
    assert resp.status_code == 200
    assert "control-banner" not in resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["force-cycle", "pause", "resume"])
async def test_there_is_no_such_control(
    *, controls_app: tuple[Starlette, _Controls], action: str
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/controls/{action}")
    assert resp.status_code == 404
    assert controls.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "call", "done"),
    [("restart", "request_shutdown", "restarted")],
)
async def test_each_control_dispatches_and_redirects_to_the_dashboard(
    *, controls_app: tuple[Starlette, _Controls], action: str, call: str, done: str
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/controls/{action}")
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/?done={done}"
    assert controls.calls == [call]


@pytest.mark.parametrize(
    ("action", "banner"),
    [("restart", "Restart requested. The service goes offline briefly, then returns.")],
)
@pytest.mark.asyncio
async def test_each_control_followed_lands_on_its_dashboard_banner(
    *, controls_app: tuple[Starlette, _Controls], action: str, banner: str
) -> None:
    app, controls = controls_app
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", follow_redirects=True
    ) as client:
        resp = await client.post(f"/controls/{action}")
    assert resp.status_code == 200
    assert f'<p class="control-banner" role="status">{banner}</p>' in resp.text
    assert len(controls.calls) == 1


# The retry control (lot 5, D4): a form on each row the rule admits, its POST redirecting to /node.
_RETRY_URL = f"/controls/downloads/{_DOWNLOAD.file.file_id.hex()}/retry"
_RETRIED = (
    "Retry requested. The next download round removes the download, then queues the file again"
    " if it is still a candidate."
)


@pytest.mark.parametrize(
    ("state", "failure_reason"),
    [
        (DownloadState.FAILED, FailureReason.REJECTED),
        (DownloadState.FAILED, FailureReason.LOST),
        (DownloadState.ABANDONED, None),
    ],
    ids=["failed-as-rejected", "failed-as-lost", "abandoned"],
)
@pytest.mark.asyncio
async def test_node_page_offers_a_retry_on_a_download_abandoned_or_failed_as_rejected_or_lost(
    *, state: DownloadState, failure_reason: FailureReason | None
) -> None:
    download = replace(_DOWNLOAD, state=state, failure_reason=failure_reason)
    text = await _node_page(replace(_NODE_STATE, downloads=(download,)))
    assert text.count('<form method="post"') == 1
    assert f'<form method="post" action="{_RETRY_URL}">' in text


@pytest.mark.parametrize(
    ("state", "failure_reason"),
    [(DownloadState.FAILED, FailureReason.ERROR), (DownloadState.DOWNLOADING, None)],
    ids=["failed-as-error", "downloading"],
)
@pytest.mark.asyncio
async def test_node_page_offers_no_retry_on_a_download_the_rule_refuses(
    *, state: DownloadState, failure_reason: FailureReason | None
) -> None:
    download = replace(_DOWNLOAD, state=state, failure_reason=failure_reason)
    text = await _node_page(replace(_NODE_STATE, downloads=(download,)))
    assert "/retry" not in text


@pytest.mark.parametrize(
    ("state", "failure_reason", "waiting_reason"),
    [
        (DownloadState.FAILED, FailureReason.REJECTED, None),
        (DownloadState.DOWNLOADING, None, WaitingReason.STOPPED),
    ],
    ids=["failed-as-rejected", "downloading-waiting-stopped"],
)
@pytest.mark.asyncio
async def test_node_page_offers_no_control_on_a_node_whose_download_is_off(
    *, state: DownloadState, failure_reason: FailureReason | None, waiting_reason: WaitingReason
) -> None:
    download = replace(
        _DOWNLOAD, state=state, failure_reason=failure_reason, waiting_reason=waiting_reason
    )
    node_state = replace(_NODE_STATE, downloads=(download,))
    text = await _page(_app_on_fakes(node_state=node_state, download_enabled=False), url="/node")
    assert ("<form" in text, "<details>" in text) == (False, False)


@pytest.mark.asyncio
async def test_a_retry_asks_its_use_case_and_redirects_to_the_node_page(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(_RETRY_URL)
    assert (resp.status_code, resp.headers["location"]) == (303, "/node?done=retried")
    assert controls.calls == [f"retry_download {_DOWNLOAD.file.file_id.hex()}"]


@pytest.mark.asyncio
async def test_a_retry_followed_lands_on_the_node_page_s_banner(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, _ = controls_app
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", follow_redirects=True
    ) as client:
        resp = await client.post(_RETRY_URL)
    assert resp.status_code == 200
    assert f'<p class="control-banner" role="status">{_RETRIED}</p>' in resp.text


@pytest.mark.asyncio
async def test_node_page_without_done_shows_no_banner() -> None:
    assert "control-banner" not in await _page(_app_on_fakes(), url="/node")


@pytest.mark.parametrize(
    "malformed",
    ["zz", _FILE.file_id.hex().upper(), _FILE.file_id.hex()[:31]],
    ids=["not-hex", "upper-case", "short"],
)
@pytest.mark.asyncio
async def test_a_retry_of_a_malformed_file_id_is_a_404_that_asks_for_nothing(
    *, controls_app: tuple[Starlette, _Controls], malformed: str
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/controls/downloads/{malformed}/retry")
    assert resp.status_code == 404
    assert controls.calls == []


# The abandon control (lot 5, D5, D8): a <details> on a queued or downloading row, its button
# naming the bytes received; the bytes received of the size on each row.
_ABANDON_URL = f"/controls/downloads/{_DOWNLOAD.file.file_id.hex()}/abandon"
_ABANDONED = (
    "Abandon requested. The next download round marks the download abandoned, then aMule"
    " cancels it and deletes what it received."
)
_RECEIVED_BYTES, _SIZE_BYTES = 734_003_200, 1_503_238_554  # 700.0 MiB of 1.4 GiB


async def _node_page_of(download: TrackedDownload, *, size_known: bool = True) -> str:
    node_state = replace(_NODE_STATE, downloads=(download,))
    size_bytes_by_file = {download.file: _SIZE_BYTES} if size_known else {}
    app = _app_on_fakes(node_state=node_state, size_bytes_by_file=size_bytes_by_file)
    return await _page(app, url="/node")


@pytest.mark.parametrize("state", [DownloadState.QUEUED, DownloadState.DOWNLOADING], ids=str)
@pytest.mark.asyncio
async def test_node_page_offers_an_abandon_confirmed_by_a_second_click_naming_the_bytes_received(
    state: DownloadState,
) -> None:
    text = await _node_page_of(replace(_DOWNLOAD, state=state, bytes_done=_RECEIVED_BYTES))
    assert text.count('<form method="post"') == 1
    assert (
        f'<details><summary>Abandon</summary><form method="post" action="{_ABANDON_URL}">'
        '<button type="submit">Confirm: aMule deletes the 700.0 MiB received</button>'
        "</form></details>"
    ) in re.sub(r">\s+<", "><", text)


@pytest.mark.asyncio
async def test_an_abandon_whose_bytes_are_unknown_confirms_without_them() -> None:
    text = await _node_page_of(replace(_DOWNLOAD, bytes_done=None))
    assert "Confirm: aMule deletes what it received of this file" in text


@pytest.mark.parametrize(
    ("state", "failure_reason"),
    [
        (DownloadState.FAILED, FailureReason.ERROR),
        (DownloadState.COMPLETED, None),
        (DownloadState.ABANDONED, None),
    ],
    ids=["failed-as-error", "completed", "abandoned"],
)
@pytest.mark.asyncio
async def test_node_page_offers_no_abandon_on_a_download_the_rule_refuses(
    *, state: DownloadState, failure_reason: FailureReason | None
) -> None:
    text = await _node_page_of(replace(_DOWNLOAD, state=state, failure_reason=failure_reason))
    assert ("<details>" in text, "/abandon" in text) == (False, False)


@pytest.mark.parametrize(
    ("bytes_done", "size_known", "received"),
    [
        (_RECEIVED_BYTES, True, "700.0 MiB of 1433.6 MiB"),
        (None, True, "· of 1433.6 MiB"),
        (_RECEIVED_BYTES, False, "700.0 MiB of ·"),
    ],
    ids=["both-known", "bytes-unknown", "size-unknown"],
)
@pytest.mark.asyncio
async def test_node_page_shows_each_download_s_bytes_received_of_its_size_a_dot_where_unknown(
    *, bytes_done: int | None, size_known: bool, received: str
) -> None:
    text = await _node_page_of(
        replace(_DOWNLOAD, state=DownloadState.COMPLETED, bytes_done=bytes_done),
        size_known=size_known,
    )
    assert "<th>Received</th>" in text
    assert f"<td>{received}</td>" in text


@pytest.mark.asyncio
async def test_an_abandon_asks_its_use_case_and_redirects_to_the_node_page(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(_ABANDON_URL)
    assert (resp.status_code, resp.headers["location"]) == (303, "/node?done=abandoned")
    assert controls.calls == [f"abandon_download {_DOWNLOAD.file.file_id.hex()}"]


@pytest.mark.asyncio
async def test_an_abandon_followed_lands_on_the_node_page_s_banner(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, _ = controls_app
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", follow_redirects=True
    ) as client:
        resp = await client.post(_ABANDON_URL)
    assert resp.status_code == 200
    assert f'<p class="control-banner" role="status">{_ABANDONED}</p>' in resp.text


@pytest.mark.parametrize(
    "malformed",
    ["zz", _FILE.file_id.hex().upper(), _FILE.file_id.hex()[:31]],
    ids=["not-hex", "upper-case", "short"],
)
@pytest.mark.asyncio
async def test_an_abandon_of_a_malformed_file_id_is_a_404_that_asks_for_nothing(
    *, controls_app: tuple[Starlette, _Controls], malformed: str
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/controls/downloads/{malformed}/abandon")
    assert resp.status_code == 404
    assert controls.calls == []


# The resume control (lot 5, D6): a form on a downloading row waiting stopped or paused.
_RESUME_URL = f"/controls/downloads/{_DOWNLOAD.file.file_id.hex()}/resume"


@pytest.mark.parametrize("waiting_reason", [WaitingReason.STOPPED, WaitingReason.PAUSED], ids=str)
@pytest.mark.asyncio
async def test_node_page_offers_a_resume_on_a_download_waiting_stopped_or_paused(
    waiting_reason: WaitingReason,
) -> None:
    text = await _node_page_of(replace(_DOWNLOAD, waiting_reason=waiting_reason))
    assert (
        f'<form method="post" action="{_RESUME_URL}"><button type="submit">Resume</button></form>'
    ) in re.sub(r">\s+<", "><", text)


@pytest.mark.parametrize("waiting_reason", [None, WaitingReason.NO_SOURCE], ids=str)
@pytest.mark.asyncio
async def test_node_page_offers_no_resume_on_a_download_the_rule_refuses(
    waiting_reason: WaitingReason | None,
) -> None:
    text = await _node_page_of(replace(_DOWNLOAD, waiting_reason=waiting_reason))
    assert "/resume" not in text


@pytest.mark.asyncio
async def test_a_resume_asks_its_use_case_and_lands_on_the_node_page_s_banner(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(_RESUME_URL)
        node = await client.get(resp.headers["location"])
    assert (resp.status_code, resp.headers["location"]) == (303, "/node?done=resumed")
    assert controls.calls == [f"resume_download {_DOWNLOAD.file.file_id.hex()}"]
    assert (
        '<p class="control-banner" role="status">Resume requested. The next download round that'
        " reaches aMule asks it to resume the download.</p>"
    ) in node.text


@pytest.mark.asyncio
async def test_a_resume_of_a_malformed_file_id_is_a_404_that_asks_for_nothing(
    controls_app: tuple[Starlette, _Controls],
) -> None:
    app, controls = controls_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/controls/downloads/zz/resume")
    assert (resp.status_code, controls.calls) == (404, [])


_CHANNELS = (
    ChannelStatus(channel=Channel("ed2k"), connected=True, connectable=False),
    ChannelStatus(channel=Channel("x"), connected=False, connectable=None),
)


async def _clients_section(reading: StatusReading | None, *, is_fresh: bool = True) -> str:
    client_summary = ClientSummary(
        client_name=ClientName("amuled"), reading=reading, is_fresh=is_fresh
    )
    summary = replace(_CRAWL_SUMMARY, client_summaries=(client_summary,))
    text = await _page(
        _app_on_fakes(summarize_crawl_use_case=FakeSummarizeCrawlUseCase(summary)), url="/"
    )
    return text[text.index("<h2>Clients</h2>") : text.index("<h2>Crawl</h2>")]


def _read_now(status: ClientStatus | None) -> StatusReading:
    return StatusReading(read_at=FakeTime().wall.now(), status=status)


@pytest.mark.asyncio
async def test_dashboard_shows_each_client_and_channel_of_a_current_reading() -> None:
    section = await _clients_section(_read_now(ClientStatus(version="2.3.3", channels=_CHANNELS)))
    assert "<h3>amuled</h3>" in section
    assert "<th>Connected</th>" in section
    assert "<dd>2.3.3</dd>" in section
    assert "<dt>API reachable</dt><dd>yes</dd>" in section
    assert "<dd>Read at 2026-06-12 00:00Z.</dd>" in section
    assert "<td>ed2k</td><td>yes</td><td>no</td>" in section
    assert "<td>x</td><td>no</td><td>unknown</td>" in section


@pytest.mark.asyncio
async def test_dashboard_shows_an_unknown_version() -> None:
    section = await _clients_section(_read_now(ClientStatus(version=None, channels=())))
    assert "<dt>Version</dt><dd>unknown</dd>" in section
    assert "No current channel reading." in section


@pytest.mark.asyncio
async def test_dashboard_shows_an_unreachable_client() -> None:
    section = await _clients_section(_read_now(None))
    assert "<dt>API reachable</dt><dd>no</dd>" in section
    assert "No current channel reading." in section


@pytest.mark.asyncio
async def test_dashboard_never_shows_a_stale_reading_as_current() -> None:
    section = await _clients_section(
        _read_now(ClientStatus(version="2.3.3", channels=_CHANNELS)), is_fresh=False
    )
    assert "<dd>Out of date: last reading at 2026-06-12 00:00Z.</dd>" in section
    assert "2.3.3" not in section
    assert "<dt>API reachable</dt><dd>unknown</dd>" in section
    assert "<td>ed2k</td>" not in section


@pytest.mark.asyncio
async def test_dashboard_shows_a_client_not_read_yet() -> None:
    section = await _clients_section(None, is_fresh=False)
    assert "<h3>amuled</h3>" in section
    assert "<dd>No reading yet.</dd>" in section
    assert "<dt>API reachable</dt><dd>unknown</dd>" in section


# ---------------------------------------------------------------------------
# Bidirectional column sorting (Task 3): normalizers + header builder (direct)
# and the sortable <thead> end-to-end.
# ---------------------------------------------------------------------------


def test_normalize_sort_valid_unknown_missing() -> None:
    assert _normalize_sort("size") is CatalogEntrySort.SIZE
    assert _normalize_sort("bogus") is CatalogEntrySort.LATEST_SEEN
    assert _normalize_sort("size; drop table files") is CatalogEntrySort.LATEST_SEEN
    assert _normalize_sort(None) is CatalogEntrySort.LATEST_SEEN


def test_normalize_dir_valid_unknown_missing() -> None:
    assert _normalize_direction("asc") is SortDirection.ASC
    assert _normalize_direction("bogus") is SortDirection.DESC
    assert _normalize_direction(None) is SortDirection.DESC


def test_sort_headers_default_state_no_filters() -> None:
    headers = _sort_headers(active_sort="last_seen", active_direction="desc", kept_params={})
    # active column: last_seen, showing desc; its link flips to asc. sort=last_seen is the
    # DEFAULT sort so it is OMITTED from the URL (the omit-defaults invariant); only direction=asc
    # shows.
    assert headers.latest_seen.indicator == "desc"
    assert headers.latest_seen.url == "/files?direction=asc"
    # inactive columns: no indicator, per-column default direction, sort/dir omitted when default
    assert headers.name.indicator == ""
    assert headers.name.url == "/files?sort=name&direction=asc"  # Name default dir is asc
    assert headers.size.url == "/files?sort=size"  # Size default dir desc == DEFAULT_DIR -> omitted
    assert headers.tier.url == "/files?sort=tier"


def test_sort_headers_active_column_flips_and_preserves_filters() -> None:
    headers = _sort_headers(
        active_sort="size",
        active_direction="asc",
        kept_params={"search": "keroro", "tier": "notify"},
    )
    # active column size, currently asc -> indicator asc, link flips to desc (== default -> omitted)
    assert headers.size.indicator == "asc"
    assert headers.size.url == "/files?search=keroro&tier=notify&sort=size"
    # an inactive column keeps the filters and sets its own sort + default dir
    assert headers.name.indicator == ""
    assert headers.name.url == "/files?search=keroro&tier=notify&sort=name&direction=asc"


@pytest.mark.asyncio
async def test_files_sort_by_size_renders_the_rows_in_the_order_listed() -> None:
    first, second = (
        replace(_catalog_entry(decisions=()), file=FileKey(network=Network.ED2K, native_id=h * 32))
        for h in "ca"
    )
    text, call = await _files_page(
        "/files?sort=size&direction=asc", file_listing=_listing(first, second)
    )
    _, old_key = await _files_page("/files?sort=size&dir=asc")
    assert call == replace(_DEFAULT_CALL, sort=CatalogEntrySort.SIZE, direction=SortDirection.ASC)
    assert 0 < text.index("cccccccc") < text.index("aaaaaaaa")
    # 4.x's ``dir`` is ignored: the default direction
    assert old_key == replace(_DEFAULT_CALL, sort=CatalogEntrySort.SIZE)


@pytest.mark.asyncio
async def test_files_renders_sortable_header_link() -> None:
    text, _ = await _files_page("/files")
    # the Name header is a sort link with a data-sort attribute (default state -> not active)
    assert 'href="/files?sort=name&amp;direction=asc"' in text
    assert 'data-sort="desc"' in text  # last_seen is the active default column


@pytest.mark.asyncio
async def test_target_page_headers_are_plain_text() -> None:
    text, _ = await _files_page("/targets/062A")
    # no sort links on a target page (headers tuple is empty -> the {% else %} plain label renders)
    assert "?sort=" not in text


@pytest.mark.asyncio
async def test_sort_header_links_preserve_target_and_tier_filters() -> None:
    """An active target + tier filter is carried into every sort-header link (the ordered
    ``filters`` dict is threaded into each header URL, then sort/dir override for that column)."""
    text, call = await _files_page("/files?target_id=062A&tier=download")
    assert call == replace(_DEFAULT_CALL, target_id="062A", tier=DecisionTier.DOWNLOAD)
    # the Name header keeps both filters (autoescaped & -> &amp;) then adds its own sort + dir
    assert "target_id=062A&amp;tier=download&amp;sort=name&amp;direction=asc" in text


# ---------------------------------------------------------------------------
# Filename search + tier facet (Task 4): the two builders (direct) and the
# rendered search form + facet chips end-to-end.
# ---------------------------------------------------------------------------


def test_tier_facets_all_reset_and_masks_catalog() -> None:
    facets = _tier_facets(
        file_count_by_tier={
            DecisionTier.DOWNLOAD: 1,
            DecisionTier.NOTIFY: 2,
            DecisionTier.CATALOG: 5,
        },
        active_tier=None,
        kept_params={},
    )
    assert facets[0].label == "all"
    assert facets[0].selected_flag == "1"  # no tier active → all selected
    assert facets[0].url == "/files"
    labels = [f.label for f in facets[1:]]
    assert labels == ["download", "notify", "unidentified"]  # fixed order, catalog masked
    assert facets[1].count_display == "(1)"
    assert facets[1].url == "/files?tier=download"


def test_tier_facets_selected_and_preserves_base() -> None:
    facets = _tier_facets(
        file_count_by_tier={DecisionTier.DOWNLOAD: 1, DecisionTier.NOTIFY: 2},
        active_tier=DecisionTier.NOTIFY,
        kept_params={"search": "keroro", "sort": "size"},
    )
    notify = next(f for f in facets if f.label == "notify")
    assert notify.selected_flag == "1"
    assert notify.url == "/files?search=keroro&sort=size&tier=notify"
    assert facets[0].url == "/files?search=keroro&sort=size"  # all-reset keeps base, drops tier


def test_tier_facets_only_present_tiers_appear() -> None:
    facets = _tier_facets(
        file_count_by_tier={DecisionTier.NOTIFY: 3}, active_tier=None, kept_params={}
    )
    assert [f.label for f in facets] == ["all", "notify"]


def test_search_bar_prefill_and_hidden_excludes_search() -> None:
    bar = _search_bar(search_text="keroro", kept_params={"tier": "notify", "sort": "size"})
    assert bar.search_text == "keroro"
    assert bar.hidden == (
        HiddenInputViewModel(name="tier", value="notify"),
        HiddenInputViewModel(name="sort", value="size"),
    )


def test_search_bar_no_search_text_is_empty_string() -> None:
    bar = _search_bar(search_text=None, kept_params={})
    assert bar.search_text == ""
    assert bar.hidden == ()


@pytest.mark.asyncio
async def test_files_renders_search_prefill_and_facet() -> None:
    listing = replace(_listing(), file_count_by_tier={DecisionTier.CATALOG: 1})
    text, call = await _files_page("/files?search=keroro&show_unmatched=1", file_listing=listing)
    assert call == replace(_DEFAULT_CALL, search_text="keroro", matched_only=False)
    assert 'name="search"' in text
    assert 'value="keroro"' in text  # prefill
    assert 'name="show_unmatched"' in text  # carried as a hidden input
    # one catalog-tier file → the facet shows "unidentified (1)"
    assert (
        '<a href="/files?search=keroro&amp;show_unmatched=1&amp;tier=catalog" data-selected="">'
        "unidentified (1)</a>"
    ) in text


@pytest.mark.asyncio
async def test_files_filter_bar_wraps_facets_then_search() -> None:
    """The facet chips and the search form share one .filter-bar row, chips first.

    The order is the layout contract: the row is a flex line and the form is pushed right by
    `margin-left: auto`, which only lands the form on the right if it is the LAST child.
    """
    text, _ = await _files_page("/files")
    row = re.search(r'<div class="filter-bar">(.*?)</div>', text, re.DOTALL)
    assert row is not None  # the wrapper is a div now, no longer the form itself
    inner = row.group(1)
    facet_at = inner.find('<nav class="tier-facet"')
    form_at = inner.find('<form class="files-search"')
    assert facet_at != -1  # the chips live inside the row
    assert form_at != -1  # the form lives inside the row, and carries files-search
    assert facet_at < form_at  # chips left, search right
    assert 'role="search"' in inner  # the form stays a landmark after the reclassing


@pytest.mark.asyncio
async def test_target_page_has_no_filter_bar() -> None:
    text, _ = await _files_page("/targets/062A")
    assert 'name="search"' not in text  # no search form on a target page
    assert "tier-facet" not in text  # no facet on a target page
    assert "filter-bar" not in text  # the wrapper itself renders nothing either
    assert "files-search" not in text


# ---------------------------------------------------------------------------
# Top nav: active state + the page titles it replaces
# ---------------------------------------------------------------------------

# The nav destinations, in render order: (path, label). Mirrors the table wired in
# adapters/driving/webui/app.py; a test that drifts from it fails on the label or the href.
_NAV_ENTRIES: tuple[tuple[str, str], ...] = (
    ("/", "Dashboard"),
    ("/files", "Files"),
    ("/sources", "Sources"),
    ("/node", "Node"),
    ("/console", "Console"),
)


@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "label"), _NAV_ENTRIES)
async def test_nav_marks_only_the_current_page_entry_as_active(
    *, populated_app: tuple[Starlette, str], path: str, label: str
) -> None:
    """On each nav destination: its own entry is a non-link marked aria-current="page" (the CSS
    hook that bolds it), its nav link is gone, every other entry stays a link, and exactly one
    entry is active."""
    app, _ = populated_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(path)
    assert resp.status_code == 200
    assert f'<span aria-current="page">{label}</span>' in resp.text
    assert f'<a href="{path}">{label}</a>' not in resp.text
    for other_path, other_label in _NAV_ENTRIES:
        if other_path == path:
            continue
        assert f'<a href="{other_path}">{other_label}</a>' in resp.text
    assert resp.text.count('aria-current="page"') == 1


@pytest.mark.asyncio
async def test_nav_links_to_the_amule_web_ui(populated_app: tuple[Starlette, str]) -> None:
    """The container publishes two web surfaces (design §9): the nav carries a link to amuleweb
    so the operator can reach it from here. It is an EXTERNAL entry, so it never goes active."""
    app, _ = populated_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/")
    assert f'<a href="{_AMULE_URL}">aMule</a>' in resp.text
    assert resp.text.count('aria-current="page"') == 1  # still only the current page


@pytest.mark.asyncio
async def test_nav_amule_link_uses_the_configured_base() -> None:
    """The base is configurable so the link survives a reverse proxy in front of 8080: p2pwatch
    cannot infer from the request how amuleweb is reachable from the operator's browser."""
    app = _app_on_fakes(amule_url="https://mule.example.org/amule")
    assert '<a href="https://mule.example.org/amule">aMule</a>' in await _page(app, url="/")


@pytest.mark.asyncio
async def test_nav_on_a_non_nav_path_renders_every_entry_as_a_link(
    populated_app: tuple[Starlette, str],
) -> None:
    """A page that is NOT a nav destination (here /files/{file_id_hex}, a file's page) leaves every
    entry a link and marks none active: the active entry is an EXACT path match, not a prefix."""
    app, hash_ = populated_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(_detail_url(hash_))
    assert resp.status_code == 200
    for path, label in _NAV_ENTRIES:
        assert f'<a href="{path}">{label}</a>' in resp.text
    assert "aria-current" not in resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [path for path, _ in _NAV_ENTRIES])
async def test_nav_pages_render_no_page_title(
    *, populated_app: tuple[Starlette, str], path: str
) -> None:
    """The nav destinations carry no <h1>: the title duplicated the nav, whose bold current
    entry now names the page. Their <h2> section headings stay."""
    app, _ = populated_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(path)
    assert resp.status_code == 200
    assert "<h1>" not in resp.text


@pytest.mark.asyncio
async def test_target_page_renders_its_own_heading() -> None:
    """/targets/{id} reuses files.html but is NOT a nav destination, so nothing else would name
    it: it passes its own heading in the ``headings`` tuple (files.html itself renders none)."""
    text, _ = await _files_page("/targets/062A")
    assert "<h1>Files for target 062A</h1>" in text


# ---------------------------------------------------------------------------
# The interval selector (2026-10-13-append-only-source-points.md, D6)
# ---------------------------------------------------------------------------

_OCT_8, _OCT_11 = datetime(2026, 10, 8, tzinfo=UTC), datetime(2026, 10, 11, tzinfo=UTC)
_EDGES = "<p>Periods are cut at the interval's edges.</p>"


@pytest.mark.asyncio
async def test_an_interval_of_3_days_shows_those_days_and_moves_by_3_days() -> None:
    page = await _file_page(
        replace(_FILE_DESCRIPTION, interval=Interval(since=_OCT_8, until=_OCT_11))
    )
    path, days = _detail_url(TEST_HASH), timedelta(days=3)
    assert f"<a {_href(path, since=_OCT_8 - days, until=_OCT_8)}>← Previous</a>" in page
    assert f"<a {_href(path, since=_OCT_11, until=_OCT_11 + days)}>Next →</a>" in page
    assert "Showing 2026-10-08 00:00:00Z to 2026-10-11 00:00:00Z." in page
    assert _EDGES in page


@pytest.mark.asyncio
async def test_a_clamped_interval_says_so_and_shows_its_ends_in_the_inputs() -> None:
    clamped = Interval(since=_OCT_11 - timedelta(days=7), until=_OCT_11, clamped=True)
    page = await _file_page(replace(_FILE_DESCRIPTION, interval=clamped))
    notice = "The interval requested is longer than 7 days: showing the 7 days ending at its end."
    assert f"<p>{notice}</p>" in page
    assert '<input type="datetime-local" name="from" step="1" value="2026-10-04T00:00:00">' in page
    assert '<input type="datetime-local" name="to" step="1" value="2026-10-11T00:00:00">' in page


@pytest.mark.asyncio
async def test_an_interval_ending_now_shows_no_next() -> None:
    page, path, now = await _file_page(), _detail_url(TEST_HASH), _WALL_CLOCK.now()
    assert "Showing 2026-10-07 20:00:00Z to 2026-10-14 20:00:00Z." in page
    assert (
        f"<a {_href(path, since=now - timedelta(days=14), until=now - timedelta(days=7))}>" in page
    )
    assert "Next →" not in page
    assert "longer than 7 days" not in page


@pytest.mark.asyncio
async def test_the_presets_end_at_the_now_the_use_case_read() -> None:
    now = datetime(2026, 10, 12, 6, tzinfo=UTC)  # not the wall clock's
    page = await _file_page(
        replace(_FILE_DESCRIPTION, interval=Interval(since=_OCT_8, until=_OCT_11), now=now)
    )
    path, hours = _detail_url(TEST_HASH), {"hour": 1, "6 hours": 6, "24 hours": 24, "7 days": 168}
    for label, span in hours.items():
        assert (
            f"<a {_href(path, since=now - timedelta(hours=span), until=now)}>Last {label}</a>"
            in page
        )


@pytest.mark.parametrize(
    ("path", "kept"),
    [(_USER_PAGE, {}), ("/sources/name", {"source_name": "AnimuseeFMR"})],
    ids=["source", "name"],
)
@pytest.mark.asyncio
async def test_the_source_and_name_pages_keep_their_parameters_and_their_interval(
    *, path: str, kept: dict[str, str]
) -> None:
    shown: dict[str, Any] = {
        "page": 2,
        "has_next_page": True,
        "interval": Interval(since=_OCT_8, until=_OCT_11),
    }
    app = _app_on_fakes(
        describe_source_use_case=FakeDescribeSourceUseCase(replace(_SOURCE_DESCRIPTION, **shown)),
        describe_source_name_use_case=FakeDescribeSourceNameUseCase(
            replace(_SOURCE_NAME_DESCRIPTION, **shown)
        ),
    )
    on_page_2 = {**kept, "page": "2"}
    page = await _sources_page(app, url=f"{path}?{_query(_OCT_8, until=_OCT_11, **on_page_2)}")
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{value}">' for name, value in on_page_2.items()
    )
    assert f'<form method="get">{hidden}<label>' in page
    previous_interval = _href(path, since=_OCT_8 - timedelta(days=3), until=_OCT_8, **on_page_2)
    assert f"<a {previous_interval}>← Previous</a>" in page
    same_interval = _href(path, since=_OCT_8, until=_OCT_11, **kept).removesuffix('"')
    assert f'<a {same_interval}&amp;page=1">← Previous</a>' in page
    assert f'<a {same_interval}&amp;page=3">Next →</a>' in page
    assert _EDGES in page


@pytest.mark.parametrize(
    ("path", "kept"),
    [(_USER_PAGE, {}), ("/sources/name", {"source_name": "AnimuseeFMR"})],
    ids=["source", "name"],
)
@pytest.mark.asyncio
async def test_the_source_and_name_pages_past_the_largest_offset_show_the_first_page_read(
    *, path: str, kept: dict[str, str]
) -> None:
    shown: dict[str, Any] = {
        "page": 1,
        "has_next_page": True,
        "interval": Interval(since=_OCT_8, until=_OCT_11),
    }
    app = _app_on_fakes(
        describe_source_use_case=FakeDescribeSourceUseCase(replace(_SOURCE_DESCRIPTION, **shown)),
        describe_source_name_use_case=FakeDescribeSourceNameUseCase(
            replace(_SOURCE_NAME_DESCRIPTION, **shown)
        ),
    )
    asked = {**kept, "page": str(10**20)}
    page = await _sources_page(app, url=f"{path}?{_query(_OCT_8, until=_OCT_11, **asked)}")
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{value}">' for name, value in kept.items()
    )
    assert f'<form method="get">{hidden}<label>' in page
    previous_interval = _href(path, since=_OCT_8 - timedelta(days=3), until=_OCT_8, **kept)
    assert f"<a {previous_interval}>← Previous</a>" in page
    same_interval = _href(path, since=_OCT_8, until=_OCT_11, **kept).removesuffix('"')
    assert f'<a {same_interval}&amp;page=2">Next →</a>' in page
    assert "<span>Page 1</span>" in page
    assert page.count("← Previous") == 1
