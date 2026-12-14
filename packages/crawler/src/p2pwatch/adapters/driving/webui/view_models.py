"""PRECOMPUTED view models (webui spec W-D8): the templates only iterate and interpolate
these fields. No template-side logic."""

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Top nav (shared by every page via a context processor)
# ---------------------------------------------------------------------------


@dataclass(kw_only=True, frozen=True)
class NavItemViewModel:
    """One entry of the shared top nav, precomputed (W-D8: no template logic).

    ``link`` is a 0-or-1 element tuple holding the href, so the template picks the rendering with
    ``{% for %}``/``{% else %}`` (the guard forbids ``{% if %}``): non-empty renders a link, empty
    means this entry IS the current page and renders as a non-link marked ``aria-current="page"``.
    That attribute is the CSS hook that bolds it, which is why no page needs an ``<h1>`` naming
    itself.
    """

    label: str
    link: tuple[str, ...]  # 0 or 1 element: the href, empty when this is the current page


# ---------------------------------------------------------------------------
# Dashboard · coverage per target
# ---------------------------------------------------------------------------


@dataclass(kw_only=True, frozen=True)
class TargetCoverageViewModel:
    """Dashboard row: a target's coverage."""

    target_id: str
    title: str
    status: str  # "found" | "partial" | "none"
    best_tier_display: str  # best_tier or "·"
    file_count: int


@dataclass(kw_only=True, frozen=True)
class ChannelLineViewModel:
    """Dashboard row: one channel of a client, each field "yes", "no" or "unknown"."""

    channel: str
    connected: str
    connectable: str


@dataclass(kw_only=True, frozen=True)
class ClientLineViewModel:
    """Dashboard block: one client; an old or missing reading has no channel line."""

    client_name: str
    reading: str
    version: str
    api_reachable: str
    channels: tuple[ChannelLineViewModel, ...]


# ---------------------------------------------------------------------------
# File history
# ---------------------------------------------------------------------------


@dataclass(kw_only=True, frozen=True)
class ObservationViewModel:
    """One observation of a file's timeline, precomputed."""

    filename: str
    sources: str
    keyword: str
    observed_at: str


@dataclass(kw_only=True, frozen=True)
class DecisionViewModel:
    """A current decision of a file, its instant in ISO-8601 to the microsecond."""

    target_id: str
    rule_name: str
    tier: str
    decided_at: str


# ---------------------------------------------------------------------------
# Node state (local.db)
# ---------------------------------------------------------------------------


@dataclass(kw_only=True, frozen=True)
class AbandonFormViewModel:
    """The abandon of a download, its button the second click that confirms it."""

    url: str
    confirmation: str


@dataclass(kw_only=True, frozen=True)
class TrackedDownloadViewModel:
    """One line of /node's downloads, its instants in ISO-8601 to the microsecond, an unknown
    one blank."""

    native_id: str
    target_id: str
    state: str
    queued_at: str
    completed_at: str
    latest_progress_at: str
    waiting_reason: str
    failure_reason: str
    received: str
    retry_urls: tuple[str, ...]  # 0 or 1: the retry's form, on a download it applies to
    resume_urls: tuple[str, ...]  # 0 or 1, as the retry's
    abandon_forms: tuple[AbandonFormViewModel, ...]  # 0 or 1, as the retry's


@dataclass(kw_only=True, frozen=True)
class BackoffStateViewModel:
    """One line of /node's backoff section (precomputed for the template)."""

    client_name: str
    channel: str
    attempts: int
    retry_at_display: str


@dataclass(kw_only=True, frozen=True)
class OpenAlertViewModel:
    """One alert open on /node, in its notification's two lines: "amuled unreachable for 2 min",
    then "impact: no search, no download", the second blank when it has none; since when, in UTC."""

    message: str
    detail: str
    opened_at: str


@dataclass(kw_only=True, frozen=True)
class NodeStateViewModel:
    """The node's identity and downloads, as the dashboard and /node show them, blank until
    the node records its id."""

    node_id: str
    created_at: str
    downloads: tuple[TrackedDownloadViewModel, ...]


# ---------------------------------------------------------------------------
# File explorer: a row's view model (precomputed)
# ---------------------------------------------------------------------------


@dataclass(kw_only=True, frozen=True)
class DecisionCellViewModel:
    """One current decision, resolved for display: the target locator and its episode title.

    ``target`` is the canonical id joined with its seasonal locator (``"062A / S02E11A"``), a raw
    id no longer in the catalogue, or ``"unidentified"`` (the ``catalog``-tier mask). ``title`` is
    the episode title, or ``"·"`` when there is none (unidentified / unknown id)."""

    target: str
    title: str


@dataclass(kw_only=True, frozen=True)
class CatalogEntryViewModel:
    """Row of the paginated file list: all fields precomputed (webui spec W-D8, Task 3/9).

    A file usually carries 0, 1, or 2 current decisions (``CatalogEntry.decisions``, already
    excluding retractions and the legacy ``target_id == ""`` sentinel: those never reach
    this adapter). Each current decision becomes one ``DecisionCellViewModel`` in
    ``decision_cells``:

    - no decisions at all → ``decision_cells`` is empty and ``tier_display`` is the
      literal ``"·"``.
    - per decision, ``DecisionCellViewModel.target``/``.title`` resolve via
      ``app._resolve_target_display``: a tier that identifies no target → ``"unidentified"``
      / ``"·"`` (the ``keroro_large`` catch-all, the only catalog-tier rule); otherwise the
      target is looked up in the current catalogue: found → the canonical id joined with its
      seasonal locator (e.g. ``"062A / S02E11A"``) + the episode title; not found (a
      target_id no longer in the current targets.yaml) → the raw id + ``"·"``.
    - ``tier_display`` is the shared tier when all decisions agree, else each decision listed
      as ``"{target_id}: {tier}"`` joined with ``" · "``.
    """

    file_id_hex: str  # 32 lowercase hex, the detail page's path
    short_hash: str  # of the native id
    filename: str
    sources_display: str  # the latest observation's source count
    decision_cells: tuple[
        DecisionCellViewModel, ...
    ]  # one per current decision, 0..N; () when none
    size_display: str  # human_size(size_bytes)
    latest_seen_display: str  # short_timestamp(latest_seen)
    tier_display: str  # shared tier, or "target_id: tier" per decision joined with " · "


@dataclass(kw_only=True, frozen=True)
class PageNavViewModel:
    """Paginated navigation of a list: ``prev_urls`` and ``next_urls`` hold 0 or 1 element, none
    at the list's end."""

    page: int
    prev_urls: tuple[str, ...]
    next_urls: tuple[str, ...]


@dataclass(kw_only=True, frozen=True)
class FilesSummaryViewModel:
    """Precomputed summary line for the /files explorer (spec W-D8: no template logic).

    ``summary_text`` states how many files are shown vs. catalogued; ``toggle_label`` +
    ``toggle_url`` flip between matched-only (default) and the whole catalogue.
    """

    summary_text: str
    toggle_label: str
    toggle_url: str


@dataclass(kw_only=True, frozen=True)
class SortHeaderViewModel:
    """A sortable column header, fully precomputed (W-D8). ``url`` re-sorts by this column
    (flipping direction when it is the active one, else a per-column default direction),
    preserving every active filter; ``indicator`` is ``""``, ``"asc"``, or ``"desc"`` (the
    template renders it as ``data-sort`` and CSS draws the arrow)."""

    label: str
    url: str
    indicator: str  # "" | "asc" | "desc"


@dataclass(kw_only=True, frozen=True)
class SortHeadersViewModel:
    """The five sortable headers of the /files table, one attribute per column so the fixed
    thead can interpolate ``{{ headers.name.url }}`` etc. with no template logic (W-D8)."""

    name: SortHeaderViewModel
    size: SortHeaderViewModel
    sources: SortHeaderViewModel
    latest_seen: SortHeaderViewModel
    tier: SortHeaderViewModel


@dataclass(kw_only=True, frozen=True)
class TierFacetViewModel:
    """One tier-filter option with its live count, precomputed (W-D8). ``label`` is the display
    tier (``catalog`` masked to ``"unidentified"``, or the literal ``"all"`` reset);
    ``count_display`` is ``"(<n>)"`` for a tier and ``""`` for the reset; ``url`` selects (or, for
    the reset, clears) this tier while preserving other params and resetting page;
    ``selected_flag`` is ``"1"`` or ``""`` (rendered as ``data-selected`` for CSS)."""

    label: str
    count_display: str
    url: str
    selected_flag: str


@dataclass(kw_only=True, frozen=True)
class HiddenInputViewModel:
    """One hidden form field carried by a GET form (name/value already stringified)."""

    name: str
    value: str


@dataclass(kw_only=True, frozen=True)
class SearchBarViewModel:
    """The filename search form, precomputed (W-D8): ``search_text`` prefills the text input,
    ``hidden`` carries every active param except ``search`` and ``page``, which a search keeps."""

    search_text: str
    hidden: tuple[HiddenInputViewModel, ...]


@dataclass(kw_only=True, frozen=True)
class IntervalLinkViewModel:
    """A preset of the interval selector: its label and its href."""

    label: str
    url: str


@dataclass(kw_only=True, frozen=True)
class IntervalSelectorViewModel:
    """A page's interval selector (2026-10-13-append-only-source-points.md, D6), precomputed
    (W-D8): ``hidden`` carries the page's other params, ``notices`` and ``next_urls`` hold 0 or 1
    element."""

    hidden: tuple[HiddenInputViewModel, ...]
    shown: str
    notices: tuple[str, ...]
    presets: tuple[IntervalLinkViewModel, ...]
    from_value: str
    to_value: str
    previous_url: str
    next_urls: tuple[str, ...]


@dataclass(kw_only=True, frozen=True)
class FilterBarViewModel:
    """The /files filter bar: the search form + the tier facet. Passed as a 0-or-1-element tuple
    so ``WebuiPages.target`` can reuse ``files.html`` with an empty bar (like ``summaries``)."""

    searchbar: SearchBarViewModel
    facets: tuple[TierFacetViewModel, ...]


# ---------------------------------------------------------------------------
# SQL console (spec §11) · precomputed for the logic-free template
# ---------------------------------------------------------------------------


@dataclass(kw_only=True, frozen=True)
class QueryRowViewModel:
    """One row of a query's answer: its cells already text (NULL as the literal "NULL")."""

    cells: tuple[str, ...]


@dataclass(kw_only=True, frozen=True)
class QueryAnswerViewModel:
    """A query's answer, all fields precomputed for the template (W-D8).

    ``truncated`` is a 0-or-1 element message tuple so the template can render the truncation
    banner with ``{% for t in res.truncated %}`` (the guard forbids ``{% if %}``).
    """

    columns: tuple[str, ...]
    rows: tuple[QueryRowViewModel, ...]
    row_count: int
    elapsed_ms: int
    truncated: tuple[str, ...]  # 0 or 1 message: the truncation banner text


@dataclass(kw_only=True, frozen=True)
class DbOptionViewModel:
    """One ``<select>`` option for the console DB picker. ``selected_attr`` is precomputed as the
    literal ``"selected"`` or ``""`` so the template renders ``{{ o.selected_attr }}`` with no
    logic."""

    value: str
    label: str
    selected_attr: str  # "selected" or ""


@dataclass(kw_only=True, frozen=True)
class SharingPeriodViewModel:
    """One line of a file's "Source history" (stage 4 spec, D12), precomputed for the template.

    ``name_link`` and ``source_link`` hold 0 or 1 href, empty when the period has no name or no
    user hash, so the template renders the plain text with ``{% for %}``/``{% else %}``.
    """

    source_name: str
    name_link: tuple[str, ...]
    short_hash: str
    source_link: tuple[str, ...]
    role: str
    server: str
    connectable: str  # "yes", "no" or "unknown"
    first_seen: str
    last_seen: str
    received: str  # empty when the period received nothing
    rate: str  # empty without bytes or over a single read
    node: str


@dataclass(kw_only=True, frozen=True)
class SourceKeyViewModel:
    """The source a source's page describes: its network and its user hash."""

    network: str
    native_id: str


@dataclass(kw_only=True, frozen=True)
class SourceViewModel:
    """One line of ``/sources`` (stage 4 spec, D13), its links as ``SharingPeriodViewModel``'s."""

    source_name: str
    name_link: tuple[str, ...]
    short_hash: str
    source_link: tuple[str, ...]
    latest_seen: str
    files: str


@dataclass(kw_only=True, frozen=True)
class FileSharingPeriodViewModel:
    """One period of a source's or a name's page (D13): the file it was read on, then the period."""

    filename: str  # the file's best filename
    file_link: str
    sharing_period: SharingPeriodViewModel


@dataclass(kw_only=True, frozen=True)
class ConditionCoverageViewModel:
    """One coverage condition of an explanation and its best value over the file's names."""

    condition_name: str
    value_display: str  # two decimals, on the scale of the policy's min_coverage


@dataclass(kw_only=True, frozen=True)
class FileHistoryViewModel:
    """Full view of a file: all fields precomputed for the template.

    ``decisions`` holds 0..N current decisions (latest per target, excluding retractions and
    the legacy ``target_id == ""`` sentinel) to allow the iteration
    ``{% for d in file.decisions %}`` in the template (the guard forbids {% if %}).
    ``explanation_notes`` is empty if there is no explanation, containing a single element
    (the text note) otherwise: allows conditional iteration without {% if %}.
    """

    network: str
    native_id: str
    size_bytes: int
    observations: tuple[ObservationViewModel, ...]  # one row per observation, oldest first
    sharing_periods: tuple[SharingPeriodViewModel, ...]  # one row per source period, newest first
    decisions: tuple[DecisionViewModel, ...]  # 0..N elements: for template iteration
    ed2k_link: str  # precomputed from the latest observation
    # Explanation fields (None if no explanation available)
    explanation_target_id: str | None
    explanation_rules_fired: tuple[str, ...]
    explanation_conditions_matched: tuple[str, ...]
    explanation_coverage_values: tuple[ConditionCoverageViewModel, ...]
    explanation_vetoes_fired: tuple[str, ...]
    explanation_notes: tuple[str, ...]  # 0 or 1 element: the text note itself
