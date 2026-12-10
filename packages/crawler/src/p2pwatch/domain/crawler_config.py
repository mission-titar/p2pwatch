"""``crawler.yml``'s objects, which the config adapter builds, and its rules across values."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import PurePath

from p2pwatch.domain.config_problem import ConfigProblem
from p2pwatch.domain.matching.config import MatcherConfig
from p2pwatch.domain.matching.models import TargetSegment
from p2pwatch.domain.observability.notification_destination import Audience


@dataclass(kw_only=True, frozen=True)
class BackoffConfig:
    """Exponential backoff + jitter per (client, channel) (spec §3/§5).

    ``jitter_ratio``: fraction of the nominal delay drawn as additional jitter
    (anti-thundering-herd): 0 = no jitter, 0.3 = up to +30%.
    """

    base_seconds: float
    cap_seconds: float
    factor: float
    jitter_ratio: float

    @property
    def longest_wait(self) -> timedelta:
        """The cap and its whole jitter: 390 s at a cap of 300 s and a ratio of 0.3."""
        return timedelta(seconds=self.cap_seconds * (1 + self.jitter_ratio))


@dataclass(kw_only=True, frozen=True)
class SearchConfig:
    """The ``search`` section: the keywords every search queries, and the backoff of a failure."""

    keywords: tuple[str, ...]
    backoff: BackoffConfig


@dataclass(kw_only=True, frozen=True)
class NotificationDestinationConfig:
    """A notification destination's apprise URL (secret via ``${...}``) and ``audience`` (E-D7).
    ``node_prefix: false`` drops the ``[node-id]`` prefix, for a service with its own identity."""

    url: str
    audience: Audience
    node_prefix: bool


@dataclass(kw_only=True, frozen=True)
class DownloadConfig:
    """Download policy and wiring, present ⟺ ``enabled``. ``output_directory`` is measured with
    ``statvfs`` and never opened: amuled writes the finished file, nothing here touches it."""

    poll_interval_seconds: float
    min_free_bytes: int
    lost_after: timedelta
    output_directory: str
    reappeared_after: timedelta
    sources_interval: timedelta

    @property
    def time_between_source_reads(self) -> timedelta:
        """The time between reads the carried role's max age assumes: the interval plus a margin,
        one poll, so the carried role's window and the webui's period gap keep their values."""
        return self.sources_interval + timedelta(seconds=self.poll_interval_seconds)


@dataclass(kw_only=True, frozen=True)
class WebuiConfig:
    """In-process read-only webui HTTP surface (monolith-consolidation spec §8), always served.

    The section is OPTIONAL. The uvicorn bind is FIXED at ``0.0.0.0:8080`` in the composition
    circle, not configurable here; exposure is governed by the operator's Docker compose
    (published port + networks), not by an app-level bind address.

    ``amule_url`` is where the nav's aMule link points. The two containers each publish a web
    surface and p2pwatch cannot know how its own is reached, so this is a plain configurable
    base: the default is the no-proxy case, and an operator behind a reverse proxy overrides it.

    ``source_period_gap`` is the longest gap within a displayed source period
    (2026-10-13-append-only-source-points.md, D6): a reading option, so a crawl-only node viewing
    a merged catalog has one too.
    """

    amule_url: str
    source_period_gap: timedelta


@dataclass(kw_only=True, frozen=True)
class ObservabilityConfig:
    """Observability settings (``crawler.yml``). ``log_level`` drives the global logging
    (bootstrap → setLevel); ``notifications`` = the destinations (interpolated URLs, E-D2/E-D7)."""

    log_level: str
    notification_timeout_seconds: float
    notifications: tuple[NotificationDestinationConfig, ...]


@dataclass(kw_only=True, frozen=True)
class HealthConfig:
    """The ``health`` section: amuled's status read every minute, and a watched activity stalled
    after 15 minutes without progress, by default."""

    client_status_interval: timedelta
    no_progress_alert_after: timedelta


@dataclass(kw_only=True, frozen=True)
class CrawlerConfig:
    """Unified crawler config (policy + wiring). All durations in SECONDS.

    Policy: ``search`` (keywords and backoff), ``shutdown_deadline_seconds`` (hard bound of the
    clean shutdown), ``health`` (the status interval and the stall delay).

    Wiring (ex-local): ``amule_api_password`` (the daemon's amuleapi admin password, the same
    one the aMule web UI takes; host/port are code
    constants), DB paths, ``observability``,
    ``download`` (``None`` ⟺ download off, crawl-only).
    """

    search: SearchConfig
    shutdown_deadline_seconds: float
    amule_api_password: str
    catalog_db_path: str
    local_db_path: str
    observability: ObservabilityConfig
    download: DownloadConfig | None
    webui: WebuiConfig
    health: HealthConfig


def cross_value_problems(
    config: CrawlerConfig, *, file_path: PurePath
) -> tuple[ConfigProblem, ...]:
    """Every problem of ``config`` no single value shows, once each value of its file holds."""
    return tuple(
        ConfigProblem(file_path=file_path, key=key, message=message)
        for key, message in _cross_value_problems(config)
    )


def _cross_value_problems(config: CrawlerConfig) -> Iterator[tuple[str, str]]:
    """Each key and message: no message echoes a value, one resolved from ``${NAME}`` may be a
    secret."""
    backoff = config.search.backoff
    if backoff.cap_seconds < backoff.base_seconds:
        yield "search.backoff.cap_seconds", "should be at least base_seconds"
    no_progress_alert_after = config.health.no_progress_alert_after
    if no_progress_alert_after < 2 * backoff.longest_wait:
        yield (
            "health.no_progress_alert_after_seconds",
            "should be at least twice search.backoff.cap_seconds x (1 + jitter_ratio): "
            "a channel refused twice in a row would read as stalled",
        )
    download = config.download
    poll_interval = None if download is None else timedelta(seconds=download.poll_interval_seconds)
    if poll_interval is not None and 3 * poll_interval >= no_progress_alert_after:
        yield (
            "download.poll_interval_seconds",
            "should be under a third of health.no_progress_alert_after_seconds: "
            "healthy download rounds would read as stalled",
        )


@dataclass(kw_only=True, frozen=True)
class LoadedConfig:
    """The three config files, parsed."""

    crawler_config: CrawlerConfig
    targets: tuple[TargetSegment, ...]
    matcher_config: MatcherConfig
