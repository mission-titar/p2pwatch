from datetime import timedelta
from pathlib import PurePath

from p2pwatch.domain.config_problem import ConfigProblem
from p2pwatch.domain.crawler_config import (
    BackoffConfig,
    CrawlerConfig,
    DownloadConfig,
    HealthConfig,
    ObservabilityConfig,
    SearchConfig,
    WebuiConfig,
    cross_value_problems,
)

_FILE = PurePath("/srv/crawler.yml")
_SHIPPED_BACKOFF = BackoffConfig(base_seconds=2.0, cap_seconds=300.0, factor=2.0, jitter_ratio=0.3)
_CAP_BELOW_ITS_BASE = ConfigProblem(
    file_path=_FILE, key="search.backoff.cap_seconds", message="should be at least base_seconds"
)
_STALL_DELAY_TOO_SHORT = ConfigProblem(
    file_path=_FILE,
    key="health.no_progress_alert_after_seconds",
    message="should be at least twice search.backoff.cap_seconds x (1 + jitter_ratio): "
    "a channel refused twice in a row would read as stalled",
)
_POLL_INTERVAL_TOO_LONG = ConfigProblem(
    file_path=_FILE,
    key="download.poll_interval_seconds",
    message="should be under a third of health.no_progress_alert_after_seconds: "
    "healthy download rounds would read as stalled",
)


def _default_webui() -> WebuiConfig:
    """The webui of a section that sets nothing: the default aMule link and gap."""
    return WebuiConfig(
        amule_url="http://localhost:4711",
        source_period_gap=timedelta(seconds=990),
    )


def _download(*, poll_interval_seconds: float) -> DownloadConfig:
    return DownloadConfig(
        poll_interval_seconds=poll_interval_seconds,
        min_free_bytes=1,
        lost_after=timedelta(hours=1),
        output_directory="/data/out",
        reappeared_after=timedelta(hours=1),
        sources_interval=timedelta(seconds=120),
    )


def _config(
    *,
    backoff: BackoffConfig = _SHIPPED_BACKOFF,
    download: DownloadConfig | None = None,
    no_progress_alert_after: timedelta = timedelta(minutes=15),
) -> CrawlerConfig:
    return CrawlerConfig(
        search=SearchConfig(keywords=("keroro",), backoff=backoff),
        shutdown_deadline_seconds=10.0,
        amule_api_password="secret",
        catalog_db_path="/data/catalog.db",
        local_db_path="/data/local.db",
        observability=ObservabilityConfig(
            log_level="INFO", notification_timeout_seconds=5.0, notifications=()
        ),
        download=download,
        webui=_default_webui(),
        health=HealthConfig(
            client_status_interval=timedelta(minutes=1),
            no_progress_alert_after=no_progress_alert_after,
        ),
    )


def _with_backoff(*, base_seconds: float, cap_seconds: float) -> CrawlerConfig:
    backoff = BackoffConfig(
        base_seconds=base_seconds, cap_seconds=cap_seconds, factor=2.0, jitter_ratio=0.3
    )
    return _config(backoff=backoff)


def test_a_backoff_cap_at_its_base_is_no_problem() -> None:
    config = _with_backoff(base_seconds=10.0, cap_seconds=10.0)
    assert cross_value_problems(config, file_path=_FILE) == ()


def test_a_backoff_cap_below_its_base_is_a_problem() -> None:
    config = _with_backoff(base_seconds=10.0, cap_seconds=9.5)
    assert cross_value_problems(config, file_path=_FILE) == (_CAP_BELOW_ITS_BASE,)


def test_a_stall_delay_at_twice_the_backoff_s_longest_wait_is_no_problem() -> None:
    # A wait of up to 100 s plus half of it in jitter: 150 s, twice that 300 s.
    backoff = BackoffConfig(base_seconds=2.0, cap_seconds=100.0, factor=2.0, jitter_ratio=0.5)
    config = _config(backoff=backoff, no_progress_alert_after=timedelta(seconds=300))
    assert cross_value_problems(config, file_path=_FILE) == ()


def test_a_stall_delay_of_780_s_holds_the_shipped_backoff() -> None:
    config = _config(no_progress_alert_after=timedelta(seconds=780))
    assert cross_value_problems(config, file_path=_FILE) == ()


def test_a_stall_delay_under_twice_the_backoff_s_longest_wait_is_a_problem() -> None:
    config = _config(no_progress_alert_after=timedelta(seconds=779.999))
    assert cross_value_problems(config, file_path=_FILE) == (_STALL_DELAY_TOO_SHORT,)


def test_a_poll_interval_under_a_third_of_the_stall_delay_is_no_problem() -> None:
    config = _config(download=_download(poll_interval_seconds=299.999))
    assert cross_value_problems(config, file_path=_FILE) == ()


def test_a_poll_interval_at_a_third_of_the_stall_delay_is_a_problem() -> None:
    config = _config(download=_download(poll_interval_seconds=300.0))
    assert cross_value_problems(config, file_path=_FILE) == (_POLL_INTERVAL_TOO_LONG,)


def test_every_problem_across_values_is_reported() -> None:
    backoff = BackoffConfig(base_seconds=400.0, cap_seconds=300.0, factor=2.0, jitter_ratio=0.3)
    config = _config(
        backoff=backoff,
        download=_download(poll_interval_seconds=300.0),
        no_progress_alert_after=timedelta(seconds=600),
    )
    assert cross_value_problems(config, file_path=_FILE) == (
        _CAP_BELOW_ITS_BASE,
        _STALL_DELAY_TOO_SHORT,
        _POLL_INTERVAL_TOO_LONG,
    )


def test_the_sources_are_read_a_poll_after_their_interval() -> None:
    # The step runs on the first round past its interval
    # (2026-10-13-append-only-source-points.md, D3).
    config = _download(poll_interval_seconds=30.0)
    assert config.time_between_source_reads == timedelta(seconds=150)
