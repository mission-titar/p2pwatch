"""Starlette application factory (webui spec, Task 11).

``build_app`` builds ``WebuiPages`` over the pages' driving ports and routes each path to one of
its methods: no ``app.state``.
"""

import csv
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, assert_never
from urllib.parse import parse_qs, urlencode

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates

from p2pwatch.adapters.driving.webui.format import (
    average_rate,
    human_size,
    input_timestamp,
    parse_instant,
    seasonal_locator,
    short_hash,
    short_timestamp,
    size_in_mib,
    utc_timestamp,
)
from p2pwatch.adapters.driving.webui.prometheus_text import (
    PROMETHEUS_TEXT_MEDIA_TYPE,
    prometheus_text,
)
from p2pwatch.adapters.driving.webui.view_models import (
    AbandonFormViewModel,
    BackoffStateViewModel,
    CatalogEntryViewModel,
    ChannelLineViewModel,
    ClientLineViewModel,
    ConditionCoverageViewModel,
    DbOptionViewModel,
    DecisionCellViewModel,
    DecisionViewModel,
    FileHistoryViewModel,
    FileSharingPeriodViewModel,
    FilesSummaryViewModel,
    FilterBarViewModel,
    HiddenInputViewModel,
    IntervalLinkViewModel,
    IntervalSelectorViewModel,
    NavItemViewModel,
    NodeStateViewModel,
    ObservationViewModel,
    OpenAlertViewModel,
    PageNavViewModel,
    QueryAnswerViewModel,
    QueryRowViewModel,
    SearchBarViewModel,
    SharingPeriodViewModel,
    SortHeadersViewModel,
    SortHeaderViewModel,
    SourceKeyViewModel,
    SourceViewModel,
    TargetCoverageViewModel,
    TierFacetViewModel,
    TrackedDownloadViewModel,
)
from p2pwatch.adapters.driving.webui.webui_reads import WebuiReads
from p2pwatch.adapters.driving.webui.webui_reads_scope import WebuiReadsScope
from p2pwatch.application.ports.driving.abandon_download_use_case import AbandonDownloadUseCase
from p2pwatch.application.ports.driving.describe_health_use_case import DescribeHealthUseCase
from p2pwatch.application.ports.driving.list_node_metrics_use_case import ListNodeMetricsUseCase
from p2pwatch.application.ports.driving.request_shutdown_use_case import RequestShutdownUseCase
from p2pwatch.application.ports.driving.resume_download_use_case import ResumeDownloadUseCase
from p2pwatch.application.ports.driving.retry_download_use_case import RetryDownloadUseCase
from p2pwatch.application.ports.driving.run_console_query_use_case import RunConsoleQueryUseCase
from p2pwatch.application.ports.driving.summarize_crawl_use_case import ClientSummary
from p2pwatch.domain.catalog_entry import CatalogEntry, CatalogEntrySort, SortDirection
from p2pwatch.domain.console_query import ConsoleDatabase, QueryAnswer, QueryFailure
from p2pwatch.domain.download.action import can_abandon, can_resume, can_retry
from p2pwatch.domain.ed2k_link import build_ed2k_link
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.health.open_alert import OpenAlert
from p2pwatch.domain.identifiers import FileId, SourceId
from p2pwatch.domain.interval import (
    MAX_INTERVAL_SPAN,
    Interval,
    interval_ending,
)
from p2pwatch.domain.known_source import KnownSource
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.node_state import NodeState, TrackedDownload
from p2pwatch.domain.observability.notification import RelayedLogLine
from p2pwatch.domain.observability.policy import plan_observability
from p2pwatch.domain.observation import FileObservation
from p2pwatch.domain.sharing_period import SharingPeriod
from p2pwatch.domain.source import SourceKey
from p2pwatch.domain.source_history import SourceUnderName

# A file's or a source's page path segment: its file_id or source_id as 32 lowercase hex.
_HEX_ID = re.compile(r"[0-9a-f]{32}")

_INTERVAL_PRESETS: tuple[tuple[str, timedelta], ...] = (
    ("Last hour", timedelta(hours=1)),
    ("Last 6 hours", timedelta(hours=6)),
    ("Last 24 hours", timedelta(hours=24)),
    ("Last 7 days", MAX_INTERVAL_SPAN),
)
_CLAMPED_NOTICE = (
    "The interval requested is longer than 7 days: showing the 7 days ending at its end."
)
# The top-nav destinations, in render order: (path, label). The single source of truth for what
# base.html renders; every page reaches all of them.
_NAV_DESTINATIONS: tuple[tuple[str, str], ...] = (
    ("/", "Dashboard"),
    ("/files", "Files"),
    ("/sources", "Sources"),
    ("/node", "Node"),
    ("/console", "Console"),
)


@dataclass(frozen=True, kw_only=True)
class _NavContext:
    """The context processor that gives EVERY TemplateResponse its ``nav_items`` (no
    handler has to pass them). The entry whose path matches the request exactly loses its link,
    which base.html then renders as the bold current page: that is what replaces the per-page
    ``<h1>``.

    The match is exact, so a sub-page (``/files/{file_id_hex}``, ``/targets/{id}``) marks no entry
    active: it is not itself a nav destination, and it names itself with its own heading.

    The last entry is the aMule container's web surface, amuleapi's own UI. Its base
    is operator-configured: p2pwatch cannot know how it is reachable from the browser.
    """

    amule_url: str

    def __call__(self, request: Request, /) -> dict[str, Any]:
        current = request.url.path
        return {
            "nav_items": (
                *(
                    NavItemViewModel(label=label, link=() if path == current else (path,))
                    for path, label in _NAV_DESTINATIONS
                ),
                NavItemViewModel(label="aMule", link=(self.amule_url,)),
            )
        }


def _resolve_target_display(
    catalog_entry: CatalogEntry, *, segment_by_id: Mapping[TargetId, TargetSegment]
) -> list[tuple[str, str]]:
    """Per-decision ``(target, title)`` pairs for a catalog entry, in the entry's
    decision order (by target_id). Empty when the file has no current decision. The
    ``catalog → "unidentified"`` mask is applied per decision (``keroro_large`` is the only
    catalog-tier rule; cf. ``view_models.CatalogEntryViewModel``)."""
    resolved: list[tuple[str, str]] = []
    for decision in catalog_entry.decisions:
        if not decision.tier.identifies_target:
            resolved.append(("unidentified", "·"))
            continue
        segment = segment_by_id.get(decision.target_id)
        if segment is None:
            resolved.append((decision.target_id, "·"))
            continue
        locator = seasonal_locator(
            season=segment.season, seasonal_number=segment.seasonal_number, letter=segment.letter
        )
        resolved.append((f"{decision.target_id} / {locator}", segment.title))
    return resolved


def _catalog_entry_view_models(
    catalog_entries: Iterable[CatalogEntry], *, segment_by_id: Mapping[TargetId, TargetSegment]
) -> list[CatalogEntryViewModel]:
    """Convert catalog entries into ``CatalogEntryViewModel`` view models: one row per file, the
    file's (usually two) segment decisions surfaced as one ``DecisionCellViewModel`` each in
    ``decision_cells`` while ``tier_display`` still aggregates (shared tier, or per-target
    joined with ``" · "``). Shared by ``WebuiPages.files`` and ``WebuiPages.target``."""
    rows = []
    for catalog_entry in catalog_entries:
        if catalog_entry.decisions:
            pairs = _resolve_target_display(catalog_entry, segment_by_id=segment_by_id)
            decision_cells = tuple(
                DecisionCellViewModel(target=target, title=title) for target, title in pairs
            )
            tier_values = {decision.tier for decision in catalog_entry.decisions}
            if len(tier_values) == 1:
                tier_display = str(catalog_entry.decisions[0].tier)
            else:
                tier_display = " · ".join(
                    f"{decision.target_id}: {decision.tier}" for decision in catalog_entry.decisions
                )
        else:
            decision_cells = ()
            tier_display = "·"
        latest = catalog_entry.latest_observation
        rows.append(
            CatalogEntryViewModel(
                file_id_hex=catalog_entry.file.file_id.hex(),
                short_hash=short_hash(catalog_entry.file.native_id),
                filename=latest.reported_file.filename,
                sources_display=str(latest.reported_file.source_count),
                decision_cells=decision_cells,
                size_display=human_size(latest.reported_file.size_bytes),
                latest_seen_display=short_timestamp(latest.observed_at.isoformat()),
                tier_display=tier_display,
            )
        )
    return rows


def _observation_view_model(observation: FileObservation) -> ObservationViewModel:
    """An observation as one timeline line, its instant in ISO-8601 to the microsecond."""
    reported_file = observation.reported_file
    return ObservationViewModel(
        filename=reported_file.filename,
        sources=str(reported_file.source_count),
        keyword=reported_file.keyword,
        observed_at=observation.observed_at.isoformat(timespec="microseconds"),
    )


def _name_link(source_name: str | None) -> tuple[str, ...]:
    """The name page's href (D13), none without a name."""
    if source_name is None:
        return ()
    return (f"/sources/name?{urlencode({'source_name': source_name})}",)


def _source_link(source: SourceKey | None) -> tuple[str, ...]:
    """The source page's href (D13), none without a user hash."""
    return () if source is None else (f"/sources/{source.source_id.hex()}",)


def _sharing_period_view_model(period: SharingPeriod) -> SharingPeriodViewModel:
    """A sharing period as one line; its name links to the name page, its hash to the source
    page."""
    source_name, source = period.source_name, period.source
    return SharingPeriodViewModel(
        source_name="unknown" if source_name is None else source_name,
        name_link=_name_link(source_name),
        short_hash="unknown" if source is None else short_hash(source.native_id),
        source_link=_source_link(source),
        role=period.role,
        server=period.server or "unknown",
        connectable=_YES_NO[period.connectable],
        first_seen=utc_timestamp(period.first_seen_at),
        last_seen=utc_timestamp(period.last_seen_at),
        received=human_size(period.received_bytes) if period.received_bytes else "",
        rate=average_rate(
            period.received_bytes,
            first_seen_at=period.first_seen_at,
            last_seen_at=period.last_seen_at,
        ),
        node=period.node_id,
    )


def _requested_ends(request: Request) -> tuple[datetime | None, datetime | None]:
    """The interval's ends the query asks for, ``None`` where absent or malformed."""
    query_params = request.query_params
    return parse_instant(query_params.get("from")), parse_instant(query_params.get("to"))


def _interval_params(request: Request) -> dict[str, str]:
    """The request's own ``from`` and ``to``, which a page's list links keep."""
    query_params = request.query_params
    return {key: query_params[key] for key in ("from", "to") if key in query_params}


def _page_param(page: int) -> dict[str, str]:
    """The ``page`` param an interval's links keep, none on the first page."""
    return {"page": str(page)} if page > 1 else {}


def _interval_url(shown: Interval, *, path: str, kept_params: dict[str, str]) -> str:
    """The page at ``path`` showing ``shown``, its other params ``kept_params``."""
    ends = {"from": utc_timestamp(shown.since), "to": utc_timestamp(shown.until)}
    return f"{path}?{urlencode({**kept_params, **ends})}"


def _interval_selector(
    interval: Interval, *, now: datetime, path: str, kept_params: dict[str, str]
) -> IntervalSelectorViewModel:
    """The selector of the page at ``path``, whose other params are ``kept_params`` (D6): the
    presets end ``now``, and Next is offered until the interval reaches it."""
    return IntervalSelectorViewModel(
        hidden=tuple(
            HiddenInputViewModel(name=name, value=value) for name, value in kept_params.items()
        ),
        shown=f"{utc_timestamp(interval.since)} to {utc_timestamp(interval.until)}",
        notices=(_CLAMPED_NOTICE,) if interval.clamped else (),
        presets=tuple(
            IntervalLinkViewModel(
                label=label,
                url=_interval_url(
                    interval_ending(now, span=span), path=path, kept_params=kept_params
                ),
            )
            for label, span in _INTERVAL_PRESETS
        ),
        from_value=input_timestamp(interval.since),
        to_value=input_timestamp(interval.until),
        previous_url=_interval_url(interval.shifted(-1), path=path, kept_params=kept_params),
        next_urls=()
        if interval.until >= now
        else (_interval_url(interval.shifted(1), path=path, kept_params=kept_params),),
    )


def _known_source_view_model(known_source: KnownSource) -> SourceViewModel:
    """A source as one line of ``/sources``."""
    source_name = known_source.source_name
    return SourceViewModel(
        source_name="unknown" if source_name is None else source_name,
        name_link=_name_link(source_name),
        short_hash=short_hash(known_source.source.native_id),
        source_link=_source_link(known_source.source),
        latest_seen=utc_timestamp(known_source.latest_seen_at),
        files=str(known_source.file_count),
    )


def _source_under_name_view_model(source_under_name: SourceUnderName) -> SourceViewModel:
    """A source under one of its names, as one line of a source's or a name's page."""
    return SourceViewModel(
        source_name=source_under_name.source_name,
        name_link=_name_link(source_under_name.source_name),
        short_hash=short_hash(source_under_name.source.native_id),
        source_link=_source_link(source_under_name.source),
        latest_seen=utc_timestamp(source_under_name.latest_seen_at),
        files=str(source_under_name.file_count),
    )


def _file_sharing_period_view_model(
    period: SharingPeriod, *, best_filename: str
) -> FileSharingPeriodViewModel:
    """A period of a source's or a name's page, with the file it was read on."""
    return FileSharingPeriodViewModel(
        filename=best_filename,
        file_link=f"/files/{period.file.file_id.hex()}",
        sharing_period=_sharing_period_view_model(period),
    )


def _normalize_param(raw: str | None) -> str | None:
    """Normalize a query param: whitespace stripped, empty ⇒ ``None``. Without it, an HTML
    select with an empty option sends ``?target_id=`` → ``""`` → ``dec.target_id = ''`` matches
    NOTHING → 0 results with no message (webui-security#0/filters)."""
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def _page_number(raw: str | None) -> int:
    """The ``page`` param, 1 when absent or not a number."""
    try:
        page = int(raw or "1")
    except ValueError:
        page = 1
    # ``max(1, ...)`` (webui-security#2): ``?page=0`` → OFFSET=-50 which SQLite treats as 0.
    return max(1, page)


def _page_nav(
    page: int, *, has_next_page: bool, base_path: str, kept_params: dict[str, str]
) -> PageNavViewModel:
    """Precompute the prev/next links for a page (W-D8: view model, no template logic)."""
    prev_urls: tuple[str, ...] = ()
    next_urls: tuple[str, ...] = ()
    if page > 1:
        prev = dict(kept_params)
        prev["page"] = str(page - 1)
        prev_urls = (f"{base_path}?{urlencode(prev)}",)
    if has_next_page:
        nxt = dict(kept_params)
        nxt["page"] = str(page + 1)
        next_urls = (f"{base_path}?{urlencode(nxt)}",)
    return PageNavViewModel(page=page, prev_urls=prev_urls, next_urls=next_urls)


def _files_summary(
    matched_count: int, *, total_count: int, show_unmatched: bool, kept_params: dict[str, str]
) -> FilesSummaryViewModel:
    """Precompute the /files summary line + matched/all toggle (W-D8: no template logic).

    The toggle preserves the active filters and drops ``page`` (counts differ between modes,
    so page N may not exist → back to page 1)."""
    if show_unmatched:
        summary_text = (
            f"Showing all catalogued files: {total_count:,} catalogued ({matched_count:,} matched)."
        )
        toggle_label = "Matched only"
        toggle_params = dict(kept_params)  # drop show_unmatched → matched only
    else:
        summary_text = (
            f"Showing matched files only: {matched_count:,} of {total_count:,} catalogued."
        )
        toggle_label = "Show all catalogued files"
        toggle_params = {**kept_params, "show_unmatched": "1"}
    toggle_url = "/files?" + urlencode(toggle_params) if toggle_params else "/files"
    return FilesSummaryViewModel(
        summary_text=summary_text, toggle_label=toggle_label, toggle_url=toggle_url
    )


# The sortable columns in display order: (allowlist key, header label).
_SORTABLE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("name", "Name"),
    ("size", "Size"),
    ("sources", "Sources"),
    ("last_seen", "Last seen"),
    ("tier", "Tier"),
)
# A column's direction while it is not the active sort: Name reads best ascending, the metrics and
# last-seen descending (webui spec §3.1).
_DEFAULT_DIRECTION_BY_COLUMN: dict[str, str] = {
    "name": "asc",
    "size": "desc",
    "sources": "desc",
    "last_seen": "desc",
    "tier": "desc",
}
_OPPOSITE_BY_DIRECTION: dict[str, str] = {"asc": "desc", "desc": "asc"}


_DEFAULT_SORT = CatalogEntrySort.LATEST_SEEN
_DEFAULT_DIRECTION = SortDirection.DESC


def _normalize_sort(raw: str | None) -> CatalogEntrySort:
    """Map a raw ``sort`` param to its sort, or the default (unknown/missing -> default)."""
    return CatalogEntrySort(raw) if raw is not None and raw in CatalogEntrySort else _DEFAULT_SORT


def _normalize_tier(raw: str | None) -> DecisionTier | None:
    """Map a raw ``tier`` param to its tier, or no tier filter when unknown or missing."""
    return DecisionTier(raw) if raw is not None and raw in DecisionTier else None


def _normalize_target_id(raw: str | None) -> TargetId | None:
    """Map a raw ``target_id`` param to its target id, or no target filter when empty or missing."""
    normalized = _normalize_param(raw)
    return None if normalized is None else TargetId(normalized)


def _normalize_direction(raw: str | None) -> SortDirection:
    """Map a raw ``direction`` param to ``asc``/``desc``, or the default when unknown or missing."""
    return SortDirection(raw) if raw is not None and raw in SortDirection else _DEFAULT_DIRECTION


def _sort_header(
    column_key: str,
    *,
    label: str,
    active_sort: str,
    active_direction: str,
    kept_params: dict[str, str],
) -> SortHeaderViewModel:
    """Build one column header. Keeps every ``kept_params`` param and OVERRIDES ``sort`` and
    ``direction``: the active column flips direction and shows its indicator; an inactive column
    uses its default direction and no indicator. Params equal to the default are omitted from the
    URL (clean, deterministic).
    """
    active = column_key == active_sort
    next_direction = (
        _OPPOSITE_BY_DIRECTION[active_direction]
        if active
        else _DEFAULT_DIRECTION_BY_COLUMN[column_key]
    )
    indicator = active_direction if active else ""
    link_params = dict(kept_params)
    if column_key != _DEFAULT_SORT:
        link_params["sort"] = column_key
    if next_direction != _DEFAULT_DIRECTION:
        link_params["direction"] = next_direction
    url = "/files?" + urlencode(link_params) if link_params else "/files"
    return SortHeaderViewModel(label=label, url=url, indicator=indicator)


def _sort_headers(
    *, active_sort: str, active_direction: str, kept_params: dict[str, str]
) -> SortHeadersViewModel:
    """Precompute all five sortable headers (W-D8)."""
    built = {
        column_key: _sort_header(
            column_key,
            label=label,
            active_sort=active_sort,
            active_direction=active_direction,
            kept_params=kept_params,
        )
        for column_key, label in _SORTABLE_COLUMNS
    }
    return SortHeadersViewModel(
        name=built["name"],
        size=built["size"],
        sources=built["sources"],
        latest_seen=built["last_seen"],
        tier=built["tier"],
    )


def _facet_label(tier: DecisionTier) -> str:
    """Display label for a tier facet: a tier that identifies no target is masked to
    ``"unidentified"``, as in the rows; every other tier shows its own name."""
    return str(tier) if tier.identifies_target else "unidentified"


def _tier_facets(
    *,
    file_count_by_tier: Mapping[DecisionTier, int],
    active_tier: DecisionTier | None,
    kept_params: dict[str, str],
) -> tuple[TierFacetViewModel, ...]:
    """Precompute the tier facet (W-D8): an "all" reset (no count) followed by one entry per tier
    present, strongest first. ``kept_params`` are the params to preserve (the filters but
    ``tier``, plus ``sort`` and ``direction``; ``page`` already excluded); a tier entry appends
    ``tier=<t>``, the reset omits it."""
    all_url = "/files?" + urlencode(kept_params) if kept_params else "/files"
    facets = [
        TierFacetViewModel(
            label="all",
            count_display="",
            url=all_url,
            selected_flag="1" if active_tier is None else "",
        )
    ]
    for tier in sorted(DecisionTier, key=lambda tier: tier.rank, reverse=True):
        if tier not in file_count_by_tier:
            continue
        link_params = {**kept_params, "tier": tier}
        facets.append(
            TierFacetViewModel(
                label=_facet_label(tier),
                count_display=f"({file_count_by_tier[tier]})",
                url="/files?" + urlencode(link_params),
                selected_flag="1" if active_tier is tier else "",
            )
        )
    return tuple(facets)


def _search_bar(*, search_text: str | None, kept_params: dict[str, str]) -> SearchBarViewModel:
    """Precompute the search form (W-D8): the ``search`` prefill (empty string when none) + hidden
    inputs from ``kept_params`` (already without ``search`` and ``page``)."""
    hidden = tuple(HiddenInputViewModel(name=k, value=v) for k, v in kept_params.items())
    return SearchBarViewModel(search_text=search_text or "", hidden=hidden)


async def _add_security_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:  # noqa: PLR0917
    """Defense-in-depth security headers (webui-security#3).

    The webui has no built-in auth and binds 0.0.0.0 in-container, so exposure is governed by
    the operator's compose (published port + networks) plus a reverse proxy / VPN, not by the
    bind address. Jinja2 autoescape already neutralizes XSS. CSP ``default-src 'self'`` prevents
    an injected fragment from loading an external asset (a net under autoescape).
    ``X-Content-Type-Options: nosniff`` prevents a browser from re-guessing the MIME type.
    ``Referrer-Policy: no-referrer`` avoids leaking the eD2k hash to any third-party asset
    (paranoia consistent with the project's spirit).
    """
    response = await call_next(request)
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


# Human status messages shown after a POST to a ``/controls/*`` route (via the PRG
# ``?done=<code>`` param). The strings avoid em/en-dashes (project UI rule). A ``done`` code absent
# from this mapping (or no ``done`` at all) renders NO banner.
_CONTROL_MESSAGES: dict[str, str] = {
    "restarted": "Restart requested. The service goes offline briefly, then returns.",
    "retried": "Retry requested. The next download round removes the download, then queues the file"
    " again if it is still a candidate.",
    "abandoned": "Abandon requested. The next download round marks the download abandoned, then"
    " aMule cancels it and deletes what it received.",
    "resumed": "Resume requested. The next download round that reaches aMule asks it to resume the"
    " download.",
}


def _control_messages(request: Request) -> tuple[str, ...]:
    """The banner of the control ``?done=`` names, 0 or 1 message for the template's loop."""
    done = request.query_params.get("done")
    message = _CONTROL_MESSAGES.get(done) if done is not None else None
    return (message,) if message is not None else ()


_YES_NO: dict[bool | None, str] = {True: "yes", False: "no", None: "unknown"}


def _client_lines(client_summaries: tuple[ClientSummary, ...]) -> tuple[ClientLineViewModel, ...]:
    """Each client's last reading, its values shown only while fresh (stage 2 D20)."""
    lines = []
    for client_summary in client_summaries:
        client_name, reading = client_summary.client_name, client_summary.reading
        if reading is None:
            lines.append(
                ClientLineViewModel(
                    client_name=client_name,
                    reading="No reading yet.",
                    version="unknown",
                    api_reachable="unknown",
                    channels=(),
                )
            )
            continue
        read_at = short_timestamp(reading.read_at.isoformat())
        client_status = reading.status
        if not client_summary.is_fresh:
            text = f"Out of date: last reading at {read_at}."
            lines.append(
                ClientLineViewModel(
                    client_name=client_name,
                    reading=text,
                    version="unknown",
                    api_reachable="unknown",
                    channels=(),
                )
            )
        elif client_status is None:
            lines.append(
                ClientLineViewModel(
                    client_name=client_name,
                    reading=f"Read at {read_at}.",
                    version="unknown",
                    api_reachable="no",
                    channels=(),
                )
            )
        else:
            channels = tuple(
                ChannelLineViewModel(
                    channel=c.channel,
                    connected=_YES_NO[c.connected],
                    connectable=_YES_NO[c.connectable],
                )
                for c in client_status.channels
            )
            version = client_status.version or "unknown"
            lines.append(
                ClientLineViewModel(
                    client_name=client_name,
                    reading=f"Read at {read_at}.",
                    version=version,
                    api_reachable="yes",
                    channels=channels,
                )
            )
    return tuple(lines)


def _iso_instant(moment: datetime | None) -> str:
    """An instant in ISO-8601 to the microsecond, blank when unknown."""
    return "" if moment is None else moment.isoformat(timespec="microseconds")


def _reason_text(reason: StrEnum | None) -> str:
    return "" if reason is None else reason.value


def _retry_urls(download: TrackedDownload, *, controls_offered: bool) -> tuple[str, ...]:
    if not (controls_offered and can_retry(download.state, failure_reason=download.failure_reason)):
        return ()
    return (f"/controls/downloads/{download.file.file_id.hex()}/retry",)


def _resume_urls(download: TrackedDownload, *, controls_offered: bool) -> tuple[str, ...]:
    waiting_reason = download.waiting_reason
    if not (controls_offered and can_resume(download.state, waiting_reason=waiting_reason)):
        return ()
    return (f"/controls/downloads/{download.file.file_id.hex()}/resume",)


def _abandon_forms(
    download: TrackedDownload, *, controls_offered: bool
) -> tuple[AbandonFormViewModel, ...]:
    if not (controls_offered and can_abandon(download.state)):
        return ()
    deleted = (
        "what it received of this file"
        if download.bytes_done is None
        else f"the {size_in_mib(download.bytes_done)} received"
    )
    return (
        AbandonFormViewModel(
            url=f"/controls/downloads/{download.file.file_id.hex()}/abandon",
            confirmation=f"Confirm: aMule deletes {deleted}",
        ),
    )


def _received(download: TrackedDownload, *, size_bytes_by_file: Mapping[FileKey, int]) -> str:
    """``700.0 MiB of 1433.6 MiB``, a dot for a value unknown."""
    size_bytes = size_bytes_by_file.get(download.file)
    received = "·" if download.bytes_done is None else size_in_mib(download.bytes_done)
    return f"{received} of {'·' if size_bytes is None else size_in_mib(size_bytes)}"


def _node_state_view_model(
    node_state: NodeState, *, controls_offered: bool, size_bytes_by_file: Mapping[FileKey, int]
) -> NodeStateViewModel:
    """The controls on a download offered where ``controls_offered``: the Node page of a node whose
    download is on, since off, no round applies an action."""
    return NodeStateViewModel(
        node_id=node_state.node_id or "",
        created_at=_iso_instant(node_state.created_at),
        downloads=tuple(
            TrackedDownloadViewModel(
                native_id=download.file.native_id,
                target_id=download.target_id,
                state=download.state.value,
                queued_at=download.queued_at.isoformat(timespec="microseconds"),
                completed_at=_iso_instant(download.completed_at),
                latest_progress_at=_iso_instant(download.latest_progress_at),
                waiting_reason=_reason_text(download.waiting_reason),
                failure_reason=_reason_text(download.failure_reason),
                received=_received(download, size_bytes_by_file=size_bytes_by_file),
                retry_urls=_retry_urls(download, controls_offered=controls_offered),
                resume_urls=_resume_urls(download, controls_offered=controls_offered),
                abandon_forms=_abandon_forms(download, controls_offered=controls_offered),
            )
            for download in node_state.downloads
        ),
    )


def _open_alert_view_model(open_alert: OpenAlert) -> OpenAlertViewModel:
    """An alert open in the two lines its opening relays, as the operations read them, and since
    when."""
    plan = plan_observability(open_alert.alert.when_failing)
    opened_at = open_alert.opened_at.isoformat(timespec="microseconds")
    match plan.notification:
        case RelayedLogLine(message=message, detail=detail):
            return OpenAlertViewModel(message=message, detail=detail or "", opened_at=opened_at)
        case _:  # an opening that relays no line: its log line alone
            return OpenAlertViewModel(message=plan.message, detail="", opened_at=opened_at)


def _backoff_state_view_models(node_state: NodeState) -> tuple[BackoffStateViewModel, ...]:
    """Each backoff and its planned retry: its start plus its delay."""
    return tuple(
        BackoffStateViewModel(
            client_name=backoff_key.client_name,
            channel="whole client" if backoff_key.channel is None else backoff_key.channel,
            attempts=backoff_state.attempts,
            retry_at_display=(backoff_state.started_at + backoff_state.delay).isoformat(
                timespec="microseconds"
            ),
        )
        for backoff_key, backoff_state in node_state.backoff_state_by_key.items()
    )


# SQL console (spec §11). The two selectable databases, in display order: value (allowlist key)
# + human label. Neither holds a peer's address (a source is a pseudonymous id at most), so
# read-only exposure of either is fine.
_CONSOLE_DBS: tuple[tuple[ConsoleDatabase, str], ...] = (
    (ConsoleDatabase.CATALOG, "catalog.db"),
    (ConsoleDatabase.LOCAL, "local.db"),
)
_CONSOLE_UNKNOWN_DB = "Unknown database. Choose catalog.db or local.db."


def _console_db_options(selected: str) -> tuple[DbOptionViewModel, ...]:
    """Precompute the DB picker options, marking ``selected`` (W-D8: no template logic). An
    unknown ``selected`` (e.g. a bogus form value echoed back) marks none."""
    return tuple(
        DbOptionViewModel(
            value=db,
            label=label,
            selected_attr="selected" if db == selected else "",
        )
        for db, label in _CONSOLE_DBS
    )


async def _read_console_form(request: Request) -> tuple[str, str]:
    """Read the console form's ``sql`` + ``db`` fields from the urlencoded POST body.

    Parsed with stdlib ``parse_qs`` on purpose: Starlette's ``request.form()`` would pull in
    ``python-multipart``, an extra dependency the read-only console does not need (the form is a
    plain ``application/x-www-form-urlencoded`` submit, no file uploads). A form not in UTF-8,
    in its bytes or in its ``%`` escapes, answers 400."""
    raw = await request.body()
    try:
        parsed = parse_qs(raw.decode("utf-8"), keep_blank_values=True, errors="strict")
    except UnicodeDecodeError as error:
        raise HTTPException(400, "The form must be encoded in UTF-8.") from error
    return parsed.get("sql", [""])[0], parsed.get("db", [""])[0]


def _console_database(db_key: str) -> ConsoleDatabase | None:
    """The database the form names, ``None`` when it names none."""
    return ConsoleDatabase(db_key) if db_key in ConsoleDatabase else None


def _to_query_answer_view_model(query_answer: QueryAnswer, *, row_cap: int) -> QueryAnswerViewModel:
    """Build the query answer view model from a query's answer. ``truncated`` becomes a 0-or-1
    message tuple for the logic-free banner."""
    truncated = (
        (f"Results truncated to the first {row_cap:,} rows.",) if query_answer.truncated else ()
    )
    return QueryAnswerViewModel(
        columns=query_answer.columns,
        rows=tuple(QueryRowViewModel(cells=cells) for cells in query_answer.rows),
        row_count=len(query_answer.rows),
        elapsed_ms=round(query_answer.elapsed / timedelta(milliseconds=1)),
        truncated=truncated,
    )


class WebuiPages:
    """The webui's pages, one method each: ``/files`` is ``files``, reading
    ``reads.list_files_use_case`` on the reads its request opens."""

    def __init__(
        self,
        *,
        templates: Jinja2Templates,
        segment_by_id: Mapping[TargetId, TargetSegment],
        reads_scope: WebuiReadsScope,
        run_console_query_use_case: RunConsoleQueryUseCase,
        list_node_metrics_use_case: ListNodeMetricsUseCase,
        describe_health_use_case: DescribeHealthUseCase,
        request_shutdown_use_case: RequestShutdownUseCase,
        retry_download_use_case: RetryDownloadUseCase,
        abandon_download_use_case: AbandonDownloadUseCase,
        resume_download_use_case: ResumeDownloadUseCase,
    ) -> None:
        self._templates = templates
        self._segment_by_id = segment_by_id
        self._reads_scope = reads_scope
        self._run_console_query_use_case = run_console_query_use_case
        self._list_node_metrics_use_case = list_node_metrics_use_case
        self._describe_health_use_case = describe_health_use_case
        self._request_shutdown_use_case = request_shutdown_use_case
        self._retry_download_use_case = retry_download_use_case
        self._abandon_download_use_case = abandon_download_use_case
        self._resume_download_use_case = resume_download_use_case

    async def health(self, request: Request) -> JSONResponse:
        # MicroProfile Health's body: a check per alert open, named by its first line, each DOWN.
        checks = [
            {"name": _open_alert_view_model(open_alert).message, "status": "DOWN"}
            for open_alert in self._describe_health_use_case.describe_health().open_alerts
        ]
        return JSONResponse(
            {"status": "DOWN" if checks else "UP", "checks": checks},
            status_code=503 if checks else 200,
        )

    # A reading page is a ``def``: Starlette runs it in its thread pool, never on the loop.
    def dashboard(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._dashboard(request, reads=reads)

    def _dashboard(self, request: Request, *, reads: WebuiReads) -> Response:
        summary = reads.summarize_crawl_use_case.summarize_crawl()

        coverage_rows = [
            TargetCoverageViewModel(
                target_id=coverage.target_id,
                title=self._segment_by_id[coverage.target_id].title,
                status=str(coverage.status),
                best_tier_display=str(coverage.best_tier)
                if coverage.best_tier is not None
                else "·",
                file_count=coverage.file_count,
            )
            for coverage in summary.target_coverages
        ]

        return self._templates.TemplateResponse(
            request,
            "dashboard.html",
            {
                "coverage_rows": coverage_rows,
                # The dashboard lists no download, so it offers no control on one, nor its size.
                "node_state": _node_state_view_model(
                    summary.node_state, controls_offered=False, size_bytes_by_file={}
                ),
                "clients": _client_lines(summary.client_summaries),
                "messages": _control_messages(request),
            },
        )

    def files(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._files(request, reads=reads)

    def _files(self, request: Request, *, reads: WebuiReads) -> Response:
        # Filters: ``param.strip() or None`` (webui-security#0). A select with an empty option
        # sent ``?target_id=`` (empty string) that matched 0 results with no message.
        target_id_param = _normalize_target_id(request.query_params.get("target_id"))
        tier_param = _normalize_tier(request.query_params.get("tier"))
        search_text = _normalize_param(request.query_params.get("search"))
        # Presence of ``show_unmatched`` (any value) opts into the whole catalogue.
        show_unmatched = request.query_params.get("show_unmatched") is not None
        sort_param = _normalize_sort(request.query_params.get("sort"))
        direction_param = _normalize_direction(request.query_params.get("direction"))

        file_listing = reads.list_files_use_case.list_files(
            target_id=target_id_param,
            tier=tier_param,
            search_text=search_text,
            matched_only=not show_unmatched,
            sort=sort_param,
            direction=direction_param,
            page=_page_number(request.query_params.get("page")),
        )

        view_model_rows = _catalog_entry_view_models(
            file_listing.catalog_entries, segment_by_id=self._segment_by_id
        )
        # Active, non-default params (page excluded). Every URL derives from these two ordered
        # dicts, so param order is deterministic. ``filter_params`` is what a re-sort keeps;
        # ``sort_params`` is what a filter/toggle/page keeps.
        filter_params: dict[str, str] = {}
        if target_id_param is not None:
            filter_params["target_id"] = target_id_param
        if tier_param is not None:
            filter_params["tier"] = tier_param
        if search_text is not None:
            filter_params["search"] = search_text
        if show_unmatched:
            filter_params["show_unmatched"] = "1"
        sort_params: dict[str, str] = {}
        if sort_param != _DEFAULT_SORT:
            sort_params["sort"] = sort_param
        if direction_param != _DEFAULT_DIRECTION:
            sort_params["direction"] = direction_param

        sort_headers = _sort_headers(
            active_sort=sort_param, active_direction=direction_param, kept_params=filter_params
        )

        # summary toggle preserves sort and direction (not show_unmatched, which it manages itself)
        summary_kept_params = {k: v for k, v in filter_params.items() if k != "show_unmatched"}
        summary_kept_params.update(sort_params)
        summary = _files_summary(
            file_listing.matched_file_count,
            total_count=file_listing.total_file_count,
            show_unmatched=show_unmatched,
            kept_params=summary_kept_params,
        )

        # Tier facet (facet-lite: never filtered by its own tier) + filename search form. The
        # facet links carry every active param except ``tier`` and ``page`` (selecting a tier
        # replaces it, resets page); the search hidden inputs carry every active param except
        # ``search`` and ``page`` (submitting a search preserves the rest, resets page).
        facet_kept_params = {k: v for k, v in filter_params.items() if k != "tier"}
        facet_kept_params.update(sort_params)
        facets = _tier_facets(
            file_count_by_tier=file_listing.file_count_by_tier,
            active_tier=tier_param,
            kept_params=facet_kept_params,
        )

        search_kept_params = {k: v for k, v in filter_params.items() if k != "search"}
        search_kept_params.update(sort_params)
        searchbar = _search_bar(search_text=search_text, kept_params=search_kept_params)

        filter_bar = FilterBarViewModel(searchbar=searchbar, facets=facets)

        nav = _page_nav(
            file_listing.page,
            has_next_page=file_listing.has_next_page,
            base_path="/files",
            kept_params={**filter_params, **sort_params},
        )
        return self._templates.TemplateResponse(
            request,
            "files.html",
            {
                "rows": view_model_rows,
                "nav": nav,
                "headings": (),  # the nav's bold "Files" entry already names this page
                "summaries": (summary,),
                "sort_headers": (sort_headers,),
                "filter_bar": (filter_bar,),
            },
        )

    def sources(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._sources(request, reads=reads)

    def _sources(self, request: Request, *, reads: WebuiReads) -> Response:
        search_text = _normalize_param(request.query_params.get("search"))
        source_listing = reads.list_sources_use_case.list_sources(
            search_text=search_text, page=_page_number(request.query_params.get("page"))
        )
        count = source_listing.source_count
        kept_params = {} if search_text is None else {"search": search_text}
        return self._templates.TemplateResponse(
            request,
            "sources.html",
            {
                "rows": tuple(map(_known_source_view_model, source_listing.known_sources)),
                "nav": _page_nav(
                    source_listing.page,
                    has_next_page=source_listing.has_next_page,
                    base_path="/sources",
                    kept_params=kept_params,
                ),
                "summary": (
                    f"Sources recorded: {count:,}."
                    if search_text is None
                    else f"Sources matching the search: {count:,}."
                ),
                "search_text": search_text or "",
            },
        )

    def source(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._source(request, reads=reads)

    def _source(self, request: Request, *, reads: WebuiReads) -> Response:
        source_id_hex: str = request.path_params["source_id_hex"]
        requested_since, requested_until = _requested_ends(request)
        description = (
            reads.describe_source_use_case.describe_source(
                SourceId(bytes.fromhex(source_id_hex)),
                page=_page_number(request.query_params.get("page")),
                requested_since=requested_since,
                requested_until=requested_until,
            )
            if _HEX_ID.fullmatch(source_id_hex)
            else None
        )
        if description is None:
            return self._templates.TemplateResponse(request, "404.html", {}, status_code=404)
        source_history, path = description.source_history, f"/sources/{source_id_hex}"
        best_filename_by_file = source_history.best_filename_by_file
        return self._templates.TemplateResponse(
            request,
            "source_history.html",
            {
                "source": SourceKeyViewModel(
                    network=str(source_history.source.network),
                    native_id=source_history.source.native_id,
                ),
                "names": tuple(
                    map(_source_under_name_view_model, source_history.source_under_names)
                ),
                "periods": tuple(
                    _file_sharing_period_view_model(
                        period, best_filename=best_filename_by_file[period.file]
                    )
                    for period in source_history.sharing_periods
                ),
                "nav": _page_nav(
                    description.page,
                    has_next_page=description.has_next_page,
                    base_path=path,
                    kept_params=_interval_params(request),
                ),
                "interval": _interval_selector(
                    description.interval,
                    now=description.now,
                    path=path,
                    kept_params=_page_param(description.page),
                ),
            },
        )

    def source_name(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._source_name(request, reads=reads)

    def _source_name(self, request: Request, *, reads: WebuiReads) -> Response:
        source_name = request.query_params.get("source_name")
        requested_since, requested_until = _requested_ends(request)
        description = (
            None
            if source_name is None
            else reads.describe_source_name_use_case.describe_source_name(
                source_name,
                page=_page_number(request.query_params.get("page")),
                requested_since=requested_since,
                requested_until=requested_until,
            )
        )
        if description is None:
            return self._templates.TemplateResponse(request, "404.html", {}, status_code=404)
        source_name_history = description.source_name_history
        best_filename_by_file = source_name_history.best_filename_by_file
        path = "/sources/name"
        source_name_params = {"source_name": source_name_history.source_name}
        return self._templates.TemplateResponse(
            request,
            "source_name.html",
            {
                "source_name": source_name_history.source_name,
                "sources": tuple(
                    map(_source_under_name_view_model, source_name_history.sources_under_name)
                ),
                "periods": tuple(
                    _file_sharing_period_view_model(
                        period, best_filename=best_filename_by_file[period.file]
                    )
                    for period in source_name_history.sharing_periods
                ),
                "nav": _page_nav(
                    description.page,
                    has_next_page=description.has_next_page,
                    base_path=path,
                    kept_params={**source_name_params, **_interval_params(request)},
                ),
                "interval": _interval_selector(
                    description.interval,
                    now=description.now,
                    path=path,
                    kept_params={**source_name_params, **_page_param(description.page)},
                ),
            },
        )

    def file(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._file(request, reads=reads)

    def _file(self, request: Request, *, reads: WebuiReads) -> Response:
        file_id_hex: str = request.path_params["file_id_hex"]

        requested_since, requested_until = _requested_ends(request)
        description = (
            reads.describe_file_use_case.describe_file(
                FileId(bytes.fromhex(file_id_hex)),
                requested_since=requested_since,
                requested_until=requested_until,
            )
            if _HEX_ID.fullmatch(file_id_hex)
            else None
        )

        if description is None:
            return self._templates.TemplateResponse(request, "404.html", {}, status_code=404)
        file_history, explanation = description.file_history, description.explanation

        latest = file_history.latest_observation.reported_file
        match file_history.file.network:
            case Network.ED2K:
                ed2k_link = build_ed2k_link(
                    latest.filename,
                    size_bytes=latest.size_bytes,
                    native_id=file_history.file.native_id,
                )
            case _:  # pragma: no cover
                assert_never(file_history.file.network)

        # Explanation from the current config
        explanation_target_id: str | None = None
        explanation_rules_fired: tuple[str, ...] = ()
        explanation_conditions_matched: tuple[str, ...] = ()
        explanation_coverage_values: tuple[ConditionCoverageViewModel, ...] = ()
        explanation_vetoes_fired: tuple[str, ...] = ()
        explanation_notes: tuple[str, ...] = ()

        if explanation is not None:
            explanation_target_id = explanation.target_id
            explanation_rules_fired = explanation.rules_fired
            explanation_conditions_matched = explanation.conditions_matched
            explanation_coverage_values = tuple(
                ConditionCoverageViewModel(
                    condition_name=condition_name, value_display=f"{coverage:.2f}"
                )
                for condition_name, coverage in explanation.coverage_values
            )
            explanation_vetoes_fired = explanation.vetoes_fired
            explanation_notes = ("Evaluated against the current configuration",)

        view_model = FileHistoryViewModel(
            network=file_history.file.network,
            native_id=file_history.file.native_id,
            size_bytes=latest.size_bytes,
            observations=tuple(
                _observation_view_model(observation) for observation in file_history.observations
            ),
            sharing_periods=tuple(map(_sharing_period_view_model, description.sharing_periods)),
            decisions=tuple(
                DecisionViewModel(
                    target_id=dated.decision.target_id,
                    rule_name=dated.decision.rule_name,
                    tier=dated.decision.tier,
                    decided_at=dated.decided_at.isoformat(timespec="microseconds"),
                )
                for dated in file_history.decisions
            ),
            ed2k_link=ed2k_link,
            explanation_target_id=explanation_target_id,
            explanation_rules_fired=explanation_rules_fired,
            explanation_conditions_matched=explanation_conditions_matched,
            explanation_coverage_values=explanation_coverage_values,
            explanation_vetoes_fired=explanation_vetoes_fired,
            explanation_notes=explanation_notes,
        )

        return self._templates.TemplateResponse(
            request,
            "file_history.html",
            {
                "file": view_model,
                "interval": _interval_selector(
                    description.interval,
                    now=description.now,
                    path=f"/files/{file_id_hex}",
                    kept_params={},
                ),
            },
        )

    def target(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._target(request, reads=reads)

    def _target(self, request: Request, *, reads: WebuiReads) -> Response:
        target_id = TargetId(request.path_params["target_id"])
        file_listing = reads.list_files_use_case.list_files(
            target_id=target_id,
            tier=None,
            search_text=None,
            matched_only=False,
            sort=_DEFAULT_SORT,
            direction=_DEFAULT_DIRECTION,
            page=1,
        )

        view_model_rows = _catalog_entry_view_models(
            file_listing.catalog_entries, segment_by_id=self._segment_by_id
        )
        # No pagination here (target view: we expect few). Empty nav.
        nav = PageNavViewModel(page=1, prev_urls=(), next_urls=())
        # files.html is shared with /files, whose matched/all summary line and filter bar are
        # meaningless on a target-scoped page: pass empty tuples so they render nothing. This
        # page is NOT a nav destination, though, so unlike /files it does carry a heading.
        return self._templates.TemplateResponse(
            request,
            "files.html",
            {
                "rows": view_model_rows,
                "nav": nav,
                "headings": (f"Files for target {target_id}",),
                "summaries": (),
                "sort_headers": (),
                "filter_bar": (),
            },
        )

    def node(self, request: Request) -> Response:
        with self._reads_scope.open_reads() as reads:
            return self._node(request, reads=reads)

    def _node(self, request: Request, *, reads: WebuiReads) -> Response:
        node_description = reads.describe_node_use_case.describe_node()
        node_state = node_description.node_state
        return self._templates.TemplateResponse(
            request,
            "node.html",
            {
                "open_alerts": tuple(
                    _open_alert_view_model(open_alert)
                    for open_alert in node_description.open_alerts
                ),
                "node_state": _node_state_view_model(
                    node_state,
                    controls_offered=node_description.download_enabled,
                    size_bytes_by_file=node_description.size_bytes_by_file,
                ),
                "backoff_states": _backoff_state_view_models(node_state),
                "messages": _control_messages(request),
            },
        )

    # ------------------------------------------------------------------
    # The controls: each POST calls its use case, then redirects (PRG) to ``?done=<code>`` on the
    # dashboard for the restart, on /node for a download's, each page showing a 0-or-1 banner.
    # NO CSRF token: consistent with the no-auth, network-trust-boundary posture (spec §12).
    # ------------------------------------------------------------------

    async def restart(self, request: Request) -> Response:
        self._request_shutdown_use_case.request_shutdown()
        return RedirectResponse("/?done=restarted", status_code=303)

    async def retry_download(self, request: Request) -> Response:
        file_id_hex: str = request.path_params["file_id_hex"]
        if not _HEX_ID.fullmatch(file_id_hex):
            return self._templates.TemplateResponse(request, "404.html", {}, status_code=404)
        self._retry_download_use_case.retry_download(FileId(bytes.fromhex(file_id_hex)))
        return RedirectResponse("/node?done=retried", status_code=303)

    async def abandon_download(self, request: Request) -> Response:
        file_id_hex: str = request.path_params["file_id_hex"]
        if not _HEX_ID.fullmatch(file_id_hex):
            return self._templates.TemplateResponse(request, "404.html", {}, status_code=404)
        self._abandon_download_use_case.abandon_download(FileId(bytes.fromhex(file_id_hex)))
        return RedirectResponse("/node?done=abandoned", status_code=303)

    async def resume_download(self, request: Request) -> Response:
        file_id_hex: str = request.path_params["file_id_hex"]
        if not _HEX_ID.fullmatch(file_id_hex):
            return self._templates.TemplateResponse(request, "404.html", {}, status_code=404)
        self._resume_download_use_case.resume_download(FileId(bytes.fromhex(file_id_hex)))
        return RedirectResponse("/node?done=resumed", status_code=303)

    # ------------------------------------------------------------------
    # SQL console (spec §11): a read-only power-user console over either DB.
    # A query runs OFF the event loop via ``run_in_threadpool`` so a slow query (up to its time
    # limit) blocks neither the crawler thread nor the webui loop, only its pool slot.
    # NO CSRF token: consistent with the no-auth, network-trust-boundary posture (spec §12).
    # ------------------------------------------------------------------

    async def console(self, request: Request) -> Response:
        return self._templates.TemplateResponse(
            request,
            "console.html",
            {
                "sql": "",
                "db_options": _console_db_options("catalog"),
                "query_answers": (),
                "errors": (),
            },
        )

    async def console_run(self, request: Request) -> Response:
        sql, db_key = await _read_console_form(request)
        db_options = _console_db_options(db_key)
        database = _console_database(db_key)
        if database is None:
            return self._templates.TemplateResponse(
                request,
                "console.html",
                {
                    "sql": sql,
                    "db_options": db_options,
                    "query_answers": (),
                    "errors": (_CONSOLE_UNKNOWN_DB,),
                },
            )
        console_query_run = await run_in_threadpool(
            self._run_console_query_use_case.run_console_query, database, sql=sql
        )
        query_answer = console_query_run.query_answer
        if isinstance(query_answer, QueryFailure):
            return self._templates.TemplateResponse(
                request,
                "console.html",
                {
                    "sql": sql,
                    "db_options": db_options,
                    "query_answers": (),
                    "errors": (query_answer.message,),
                },
            )
        return self._templates.TemplateResponse(
            request,
            "console.html",
            {
                "sql": sql,
                "db_options": db_options,
                "query_answers": (
                    _to_query_answer_view_model(query_answer, row_cap=console_query_run.row_cap),
                ),
                "errors": (),
            },
        )

    async def console_csv(self, request: Request) -> Response:
        sql, db_key = await _read_console_form(request)
        database = _console_database(db_key)
        if database is None:
            return Response(_CONSOLE_UNKNOWN_DB, status_code=400, media_type="text/plain")
        console_query_run = await run_in_threadpool(
            self._run_console_query_use_case.run_console_query, database, sql=sql
        )
        query_answer = console_query_run.query_answer
        if isinstance(query_answer, QueryFailure):
            return Response(query_answer.message, status_code=400, media_type="text/plain")
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(query_answer.columns)
        writer.writerows(query_answer.rows)
        return Response(
            buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="query.csv"'},
        )

    async def metrics(self, request: Request) -> Response:
        node_metric_listing = self._list_node_metrics_use_case.list_node_metrics()
        return Response(prometheus_text(node_metric_listing), media_type=PROMETHEUS_TEXT_MEDIA_TYPE)


def build_app(
    *,
    target_segments: tuple[TargetSegment, ...],
    templates_directory: Path,
    static_directory: Path,
    request_shutdown_use_case: RequestShutdownUseCase,
    retry_download_use_case: RetryDownloadUseCase,
    abandon_download_use_case: AbandonDownloadUseCase,
    resume_download_use_case: ResumeDownloadUseCase,
    reads_scope: WebuiReadsScope,
    run_console_query_use_case: RunConsoleQueryUseCase,
    list_node_metrics_use_case: ListNodeMetricsUseCase,
    describe_health_use_case: DescribeHealthUseCase,
    amule_url: str,
) -> Starlette:
    """Build and return the wired Starlette application.

    ``target_segments`` arrive ALREADY PARSED from the caller, for their titles.

    A POST to ``/controls/restart`` or to a download's control calls its use case, which returns
    at once; the webui itself holds no write connection (spec §4/§10). ``reads_scope`` opens a
    page's reads of a database, ``run_console_query_use_case`` the console,
    ``list_node_metrics_use_case`` /metrics, ``describe_health_use_case`` /health.

    ``amule_url`` is the base the nav's aMule entry points at (design §9); the caller reads it
    from ``webui.amule_url``."""

    # No type checker reads templates: a name missing from the context raises, never prints "".
    templates = Jinja2Templates(
        env=Environment(
            loader=FileSystemLoader(templates_directory),
            autoescape=select_autoescape(),
            undefined=StrictUndefined,
        ),
        context_processors=[_NavContext(amule_url=amule_url)],
    )

    pages = WebuiPages(
        templates=templates,
        # Full segment by target_id (Task 3: seasonal locator + title resolution on /files)
        segment_by_id={seg.target_id: seg for seg in target_segments},
        reads_scope=reads_scope,
        run_console_query_use_case=run_console_query_use_case,
        list_node_metrics_use_case=list_node_metrics_use_case,
        describe_health_use_case=describe_health_use_case,
        request_shutdown_use_case=request_shutdown_use_case,
        retry_download_use_case=retry_download_use_case,
        abandon_download_use_case=abandon_download_use_case,
        resume_download_use_case=resume_download_use_case,
    )

    return Starlette(
        routes=[
            Route("/health", pages.health),
            Route("/metrics", pages.metrics),
            Route("/", pages.dashboard),
            Route("/files", pages.files),
            Route("/files/{file_id_hex}", pages.file),
            Route("/sources", pages.sources),
            # Before ``/sources/{source_id_hex}``, which would otherwise take ``name`` (D13).
            Route("/sources/name", pages.source_name),
            Route("/sources/{source_id_hex}", pages.source),
            Route("/targets/{target_id}", pages.target),
            Route("/node", pages.node),
            Route("/controls/restart", pages.restart, methods=["POST"]),
            Route(
                "/controls/downloads/{file_id_hex}/retry", pages.retry_download, methods=["POST"]
            ),
            Route(
                "/controls/downloads/{file_id_hex}/abandon",
                pages.abandon_download,
                methods=["POST"],
            ),
            Route(
                "/controls/downloads/{file_id_hex}/resume", pages.resume_download, methods=["POST"]
            ),
            Route("/console", pages.console),
            Route("/console", pages.console_run, methods=["POST"]),
            Route("/console.csv", pages.console_csv, methods=["POST"]),
            Mount("/static", StaticFiles(directory=static_directory)),
        ],
        middleware=[Middleware(BaseHTTPMiddleware, dispatch=_add_security_headers)],
    )
