"""The read-only SQL console's routes, ``/console`` and ``/console.csv`` (spec §11), on a fake of
``RunConsoleQueryUseCase``: what the form asks it, and how its run renders."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path, PurePath

import pytest
import yaml
from httpx import ASGITransport, AsyncClient, Response
from starlette.applications import Starlette

from p2pwatch.adapters.driven.config.targets_schema import targets_from_document
from p2pwatch.adapters.driven.in_memory_open_alert_store import InMemoryOpenAlertStore
from p2pwatch.adapters.driving.webui.app import build_app
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.application.ports.driving.describe_node_use_case import NodeDescription
from p2pwatch.application.ports.driving.list_files_use_case import FileListing
from p2pwatch.application.ports.driving.list_node_metrics_use_case import NodeMetricListing
from p2pwatch.application.ports.driving.list_sources_use_case import SourceListing
from p2pwatch.application.ports.driving.run_console_query_use_case import ConsoleQueryRun
from p2pwatch.application.ports.driving.summarize_crawl_use_case import CrawlSummary
from p2pwatch.application.services.describe_health_service import DescribeHealthService
from p2pwatch.domain.console_query import ConsoleDatabase, QueryAnswer, QueryFailure
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.node_state import NodeState
from tests.fakes.adapters.driven.fake_webui_reads_scope import FakeWebuiReadsScope
from tests.fakes.application.services.fake_abandon_download_use_case import (
    FakeAbandonDownloadUseCase,
)
from tests.fakes.application.services.fake_describe_file_use_case import FakeDescribeFileUseCase
from tests.fakes.application.services.fake_describe_node_use_case import FakeDescribeNodeUseCase
from tests.fakes.application.services.fake_describe_source_name_use_case import (
    FakeDescribeSourceNameUseCase,
)
from tests.fakes.application.services.fake_describe_source_use_case import FakeDescribeSourceUseCase
from tests.fakes.application.services.fake_list_files_use_case import FakeListFilesUseCase
from tests.fakes.application.services.fake_list_node_metrics_use_case import (
    FakeListNodeMetricsUseCase,
)
from tests.fakes.application.services.fake_list_sources_use_case import FakeListSourcesUseCase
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
    RunConsoleQueryCall,
)
from tests.fakes.application.services.fake_summarize_crawl_use_case import FakeSummarizeCrawlUseCase

_HASH_A = "a" * 32
_SQL = "SELECT native_id FROM files"
_ANSWER = QueryAnswer(
    columns=("native_id",), rows=((_HASH_A,),), elapsed=timedelta(milliseconds=3), truncated=False
)
_CONSOLE_QUERY_RUN = ConsoleQueryRun(query_answer=_ANSWER, row_cap=1000)
_UNKNOWN_DB = "Unknown database. Choose catalog.db or local.db."

# ---------------------------------------------------------------------------
# Route fixtures
# ---------------------------------------------------------------------------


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
        file_path=PurePath("targets.yml"),
    )


def _build(run_console_query_use_case: FakeRunConsoleQueryUseCase) -> Starlette:
    import p2pwatch.adapters.driving.webui

    templates_directory = Path(p2pwatch.adapters.driving.webui.__file__).parent / "templates"
    static_directory = Path(p2pwatch.adapters.driving.webui.__file__).parent / "static"
    node_state = NodeState(node_id=None, created_at=None, downloads=(), backoff_state_by_key={})
    return build_app(
        target_segments=_targets(),
        templates_directory=templates_directory,
        static_directory=static_directory,
        # The console routes call none of the controls.
        request_shutdown_use_case=FakeRequestShutdownUseCase(),
        retry_download_use_case=FakeRetryDownloadUseCase(),
        abandon_download_use_case=FakeAbandonDownloadUseCase(),
        resume_download_use_case=FakeResumeDownloadUseCase(),
        reads_scope=FakeWebuiReadsScope(
            WebuiReads(
                summarize_crawl_use_case=FakeSummarizeCrawlUseCase(
                    CrawlSummary(client_summaries=(), node_state=node_state, target_coverages=())
                ),
                describe_node_use_case=FakeDescribeNodeUseCase(
                    NodeDescription(
                        node_state=node_state,
                        open_alerts=(),
                        size_bytes_by_file={},
                        download_enabled=True,
                    )
                ),
                list_files_use_case=FakeListFilesUseCase(
                    FileListing(
                        catalog_entries=(),
                        page=1,
                        has_next_page=False,
                        matched_file_count=0,
                        total_file_count=0,
                        file_count_by_tier={},
                    )
                ),
                describe_file_use_case=FakeDescribeFileUseCase(None),
                list_sources_use_case=FakeListSourcesUseCase(
                    SourceListing(known_sources=(), page=1, has_next_page=False, source_count=0)
                ),
                describe_source_use_case=FakeDescribeSourceUseCase(None),
                describe_source_name_use_case=FakeDescribeSourceNameUseCase(None),
            )
        ),
        run_console_query_use_case=run_console_query_use_case,
        list_node_metrics_use_case=FakeListNodeMetricsUseCase(
            NodeMetricListing(samples_by_node_metric={})
        ),
        describe_health_use_case=DescribeHealthService(InMemoryOpenAlertStore()),
        amule_url="http://localhost:4711",
    )


async def _get(path: str) -> Response:
    app = _build(FakeRunConsoleQueryUseCase(_CONSOLE_QUERY_RUN))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path)


async def _post(
    path: str, *, form: dict[str, str], console_query_run: ConsoleQueryRun = _CONSOLE_QUERY_RUN
) -> tuple[Response, list[RunConsoleQueryCall]]:
    """The response to ``form`` posted to ``path``, the use case answering ``console_query_run``,
    and its calls."""
    run_console_query_use_case = FakeRunConsoleQueryUseCase(console_query_run)
    app = _build(run_console_query_use_case)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(path, data=form)
    return response, run_console_query_use_case.calls


async def _post_body(path: str, *, body: bytes) -> tuple[Response, list[RunConsoleQueryCall]]:
    """The response to ``body`` posted to ``path`` as a form, as a browser sees it, and the use
    case's calls."""
    run_console_query_use_case = FakeRunConsoleQueryUseCase(_CONSOLE_QUERY_RUN)
    app = _build(run_console_query_use_case)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.post(
            path,
            content=body,
            headers={"content-type": "application/x-www-form-urlencoded"},
        )
    return response, run_console_query_use_case.calls


# ---------------------------------------------------------------------------
# GET /console
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_console_renders_empty_form() -> None:
    """GET /console -> 200 with the form (textarea, Run, Download CSV, db selector), no answer."""
    resp = await _get("/console")
    assert resp.status_code == 200
    assert 'name="sql"' in resp.text
    assert 'name="db"' in resp.text
    assert ">Run<" in resp.text
    assert "Download CSV" in resp.text
    assert 'formaction="/console.csv"' in resp.text
    assert 'class="console-error"' not in resp.text
    assert 'class="console-table"' not in resp.text


@pytest.mark.asyncio
async def test_get_console_defaults_to_catalog_selected() -> None:
    """GET /console selects the catalog DB by default."""
    resp = await _get("/console")
    assert resp.status_code == 200
    assert '<option value="catalog" selected>' in resp.text
    assert '<option value="local" >' in resp.text


@pytest.mark.asyncio
async def test_console_nav_entry_links_from_elsewhere_and_is_active_on_console() -> None:
    """The base nav carries a Console entry: a link (href="/console") from any other page, and
    the active non-link on /console itself, where that href is gone by construction."""
    elsewhere = await _get("/")
    on_console = await _get("/console")
    assert elsewhere.status_code == 200
    assert '<a href="/console">Console</a>' in elsewhere.text
    assert on_console.status_code == 200
    assert '<span aria-current="page">Console</span>' in on_console.text
    assert '<a href="/console">Console</a>' not in on_console.text


# ---------------------------------------------------------------------------
# POST /console
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("database", list(ConsoleDatabase))
@pytest.mark.asyncio
async def test_post_console_runs_the_sql_on_the_chosen_database(database: ConsoleDatabase) -> None:
    """The query runs on the database the form names, which stays selected, its SQL echoed."""
    resp, calls = await _post("/console", form={"sql": _SQL, "db": database})
    assert resp.status_code == 200
    assert calls == [RunConsoleQueryCall(database=database, sql=_SQL)]
    assert f'<option value="{database}" selected>' in resp.text
    assert f">{_SQL}</textarea>" in resp.text


@pytest.mark.asyncio
async def test_post_console_renders_the_answer() -> None:
    """An answer renders its count, its time in milliseconds, its columns and its cells."""
    resp, _ = await _post("/console", form={"sql": _SQL, "db": "catalog"})
    assert resp.status_code == 200
    assert '<p class="console-meta">1 rows in 3 ms</p>' in resp.text
    assert "<th>native_id</th>" in resp.text
    assert f"<td>{_HASH_A}</td>" in resp.text
    assert 'class="console-table"' in resp.text
    assert 'class="console-truncated"' not in resp.text
    assert 'class="console-error"' not in resp.text


@pytest.mark.asyncio
async def test_post_console_answer_without_rows_says_so() -> None:
    answer = replace(_ANSWER, rows=())
    resp, _ = await _post(
        "/console",
        form={"sql": _SQL, "db": "catalog"},
        console_query_run=replace(_CONSOLE_QUERY_RUN, query_answer=answer),
    )
    assert '<p class="console-meta">0 rows in 3 ms</p>' in resp.text
    assert "<tr><td>No rows.</td></tr>" in resp.text


@pytest.mark.asyncio
async def test_post_console_bogus_db_shows_error_no_query() -> None:
    """POST db=bogus -> 200 with an error banner, no query run (no query answer table)."""
    resp, calls = await _post("/console", form={"sql": _SQL, "db": "bogus"})
    assert resp.status_code == 200
    assert f'<p class="console-error" role="alert">{_UNKNOWN_DB}</p>' in resp.text
    assert 'class="console-table"' not in resp.text
    assert " selected>" not in resp.text
    assert calls == []


@pytest.mark.asyncio
async def test_post_console_query_failure_shows_error_banner() -> None:
    """A failed query renders its message in the error banner, still HTTP 200."""
    console_query_run = replace(
        _CONSOLE_QUERY_RUN, query_answer=QueryFailure(message="SQL error: near FROM")
    )
    resp, _ = await _post(
        "/console",
        form={"sql": "SELECT FROM", "db": "catalog"},
        console_query_run=console_query_run,
    )
    assert resp.status_code == 200
    assert '<p class="console-error" role="alert">SQL error: near FROM</p>' in resp.text
    assert 'class="console-table"' not in resp.text


@pytest.mark.asyncio
async def test_post_console_truncation_banner_names_the_row_cap() -> None:
    """A truncated answer renders the banner with the cap the run carries."""
    console_query_run = ConsoleQueryRun(query_answer=replace(_ANSWER, truncated=True), row_cap=1000)
    resp, _ = await _post(
        "/console", form={"sql": _SQL, "db": "catalog"}, console_query_run=console_query_run
    )
    assert resp.status_code == 200
    assert (
        '<p class="console-truncated" role="status">Results truncated to the first 1,000 rows.</p>'
        in resp.text
    )


# ---------------------------------------------------------------------------
# POST /console.csv
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_console_csv_valid_select() -> None:
    """POST a valid SELECT to /console.csv -> text/csv attachment with the CSV body."""
    resp, calls = await _post("/console.csv", form={"sql": _SQL, "db": "local"})
    assert resp.status_code == 200
    assert calls == [RunConsoleQueryCall(database=ConsoleDatabase.LOCAL, sql=_SQL)]
    assert resp.headers["content-type"].startswith("text/csv")
    assert resp.headers["content-disposition"] == 'attachment; filename="query.csv"'
    assert resp.text == f"native_id\r\n{_HASH_A}\r\n"


@pytest.mark.asyncio
async def test_post_console_csv_bad_db_returns_400() -> None:
    """POST /console.csv with an unknown db -> 400 plain text with the error, no query run."""
    resp, calls = await _post("/console.csv", form={"sql": _SQL, "db": "bogus"})
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/plain")
    assert resp.text == _UNKNOWN_DB
    assert calls == []


@pytest.mark.asyncio
async def test_post_console_csv_query_failure_returns_400() -> None:
    """POST /console.csv with a failed query -> 400 plain text with its message."""
    console_query_run = replace(
        _CONSOLE_QUERY_RUN, query_answer=QueryFailure(message="SQL error: near FROM")
    )
    resp, _ = await _post(
        "/console.csv",
        form={"sql": "SELECT FROM", "db": "catalog"},
        console_query_run=console_query_run,
    )
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/plain")
    assert resp.text == "SQL error: near FROM"


# ---------------------------------------------------------------------------
# The form's encoding, on both routes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/console", "/console.csv"])
@pytest.mark.parametrize(
    "body",
    [b"sql=SELECT '\xe9'&db=catalog", b"sql=SELECT '%E9'&db=catalog"],
    ids=["latin-1 byte", "latin-1 escape"],
)
@pytest.mark.asyncio
async def test_post_console_form_not_in_utf8_returns_400_and_runs_nothing(
    *, path: str, body: bytes
) -> None:
    resp, calls = await _post_body(path, body=body)
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/plain")
    assert resp.text == "The form must be encoded in UTF-8."
    assert calls == []
