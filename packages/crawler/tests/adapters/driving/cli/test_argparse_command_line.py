"""The command line: one subcommand per driving port, its refusals turned into exit codes."""

import logging
from pathlib import PurePath

import pytest

from p2pwatch.adapters.driving.cli.argparse_command_line import ArgparseCommandLine
from p2pwatch.application.ports.driving.catalog_merger import (
    CatalogMerger,
    ListedSourceCatalog,
    NewCatalog,
)
from p2pwatch.application.ports.driving.config_validator import (
    ConfigReport,
    ConfigValidator,
)
from p2pwatch.application.ports.driving.crawler_runner import CrawlerRunner
from p2pwatch.application.ports.driving.health_checker import HealthChecker
from p2pwatch.domain.config_problem import ConfigProblem
from p2pwatch.domain.crawler_function import CrawlerFunction
from p2pwatch.domain.crawler_restart_error import CrawlerRestartError
from p2pwatch.domain.held_database_error import HeldDatabaseError
from p2pwatch.domain.invalid_config import InvalidConfigError
from p2pwatch.domain.merge_error import MergeError, OutputIsSourceError, PartialMergeError
from p2pwatch.domain.out_of_space_error import OutOfSpaceError
from p2pwatch.domain.refused_database_error import RefusedDatabaseError
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError
from tests.fakes.application.use_cases.fake_catalog_merger import FakeCatalogMerger
from tests.fakes.application.use_cases.fake_config_validator import FakeConfigValidator
from tests.fakes.application.use_cases.fake_health_checker import FakeHealthChecker
from tests.fakes.composition.fake_crawler_runner import FakeCrawlerRunner

_CWD = PurePath("/srv/node")
_DEFAULT_PATHS = (
    _CWD / "deploy" / "crawler.yml",
    _CWD / "deploy" / "targets.yml",
    _CWD / "deploy" / "matcher.yml",
)
_GIVEN_PATHS = (PurePath("/etc/p2pwatch/c.yml"), _CWD / "t.yml", _CWD / "m.yml")
_GIVEN_ARGV = ["--config", "/etc/p2pwatch/c.yml", "--targets", "t.yml", "--matcher", "m.yml"]


def _command_line(
    crawler_runner: CrawlerRunner | None = None,
    *,
    config_validator: ConfigValidator | None = None,
    catalog_merger: CatalogMerger | None = None,
    health_checker: HealthChecker | None = None,
    root_logger: logging.Logger | None = None,
) -> ArgparseCommandLine:
    return ArgparseCommandLine(
        crawler_runner=crawler_runner or FakeCrawlerRunner(),
        config_validator=config_validator or FakeConfigValidator(),
        catalog_merger=catalog_merger or FakeCatalogMerger(),
        health_checker=health_checker or FakeHealthChecker(),
        root_logger=root_logger or logging.Logger("root"),
        cwd=_CWD,
    )


def test_crawl_runs_the_crawler_on_the_paths_given_a_relative_one_under_cwd() -> None:
    crawler_runner = FakeCrawlerRunner()

    assert _command_line(crawler_runner=crawler_runner).run(["crawl", *_GIVEN_ARGV]) == 0

    assert crawler_runner.crawled_paths == [_GIVEN_PATHS]


def test_crawl_defaults_to_the_deploy_directory_under_the_working_directory_given() -> None:
    crawler_runner = FakeCrawlerRunner()

    assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 0

    assert crawler_runner.crawled_paths == [_DEFAULT_PATHS]


def test_crawl_refuses_to_start_with_one_line_per_problem_of_the_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    problems = (
        ConfigProblem(file_path=PurePath("/srv/c.yml"), key="search", message="missing"),
        ConfigProblem(file_path=PurePath("/srv/m.yml"), key=None, message="'rules' section"),
    )
    crawler_runner = FakeCrawlerRunner(InvalidConfigError(problems))

    assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 1

    assert capsys.readouterr().err == (
        "Invalid config, refusing to start: /srv/c.yml: search: missing\n"
        "Invalid config, refusing to start: /srv/m.yml: 'rules' section\n"
    )


def test_crawl_refuses_to_start_short_of_disk_space_in_one_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    refusal = OutOfSpaceError(
        step="pre-migration copy of /data/catalog.db",
        directory=PurePath("/data"),
        free_bytes=9_200_000_000,
        need_bytes=15_300_000_000,
        outcome="nothing written",
    )
    crawler_runner = FakeCrawlerRunner(refusal)

    assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 1

    assert capsys.readouterr().err == f"Out of disk space, refusing to start: {refusal}\n"


def test_crawl_refuses_to_start_on_a_database_another_process_holds_in_one_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    crawler_runner = FakeCrawlerRunner(
        HeldDatabaseError("/data/catalog.db is held by another process")
    )

    assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 1

    assert capsys.readouterr().err == (
        "Database in use, refusing to start: /data/catalog.db is held by another process\n"
    )


def test_crawl_refuses_a_database_it_cannot_open_in_one_line_its_trace_logged_at_debug(
    *, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    refusal = RefusedDatabaseError("file is not a database", path=PurePath("/data/catalog.db"))
    crawler_runner = FakeCrawlerRunner(refusal)

    with caplog.at_level(logging.DEBUG, logger="p2pwatch.adapters.driving.cli"):
        assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 1

    assert capsys.readouterr().err == (
        "Database refused, refusing to start: file is not a database (/data/catalog.db)\n"
    )
    assert [(record.levelno, record.exc_info) for record in caplog.records] == [
        (logging.DEBUG, (RefusedDatabaseError, refusal, refusal.__traceback__))
    ]


def test_crawl_exits_one_with_why_it_stopped_once_it_stops_for_a_restart(
    capsys: pytest.CaptureFixture[str],
) -> None:
    crawler_runner = FakeCrawlerRunner(CrawlerRestartError(CrawlerFunction.CRAWL, rebuilds=3))

    assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 1

    assert capsys.readouterr().err == "Exiting for a restart: the crawl lost after 3 rebuilds\n"


def test_crawl_exits_zero_when_the_shutdown_deadline_fires(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The bound firing is the crawler keeping its promise not to hang, not a crash.
    crawler_runner = FakeCrawlerRunner(ShutdownDeadlineError("cut after 10 s"))

    assert _command_line(crawler_runner=crawler_runner).run(["crawl"]) == 0

    assert "Shutdown deadline elapsed" in capsys.readouterr().err


def test_crawl_lets_a_timeout_error_of_the_startup_escape_as_a_crash() -> None:
    crawler_runner = FakeCrawlerRunner(TimeoutError("an amuleapi bug"))

    with pytest.raises(TimeoutError, match="an amuleapi bug"):
        _command_line(crawler_runner=crawler_runner).run(["crawl"])


def test_validate_config_validates_the_paths_given_under_cwd_and_starts_nothing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    crawler_runner = FakeCrawlerRunner()
    config_validator = FakeConfigValidator()
    command_line = _command_line(crawler_runner, config_validator=config_validator)

    assert command_line.run(["validate-config", *_GIVEN_ARGV]) == 0

    assert config_validator.validated_paths == [_GIVEN_PATHS]
    assert crawler_runner.crawled_paths == []
    assert capsys.readouterr().out == "Config valid\n"


def test_validate_config_defaults_to_the_deploy_directory_under_the_working_directory_given() -> (
    None
):
    config_validator = FakeConfigValidator()

    assert _command_line(config_validator=config_validator).run(["validate-config"]) == 0

    assert config_validator.validated_paths == [_DEFAULT_PATHS]


@pytest.mark.parametrize(
    ("key", "line"),
    [
        ("search.keywords", "Invalid config: /srv/c.yml: search.keywords: list expected\n"),
        (None, "Invalid config: /srv/c.yml: list expected\n"),
    ],
    ids=["key", "no-key"],
)
def test_validate_config_words_the_problem_of_a_wrong_config(
    *, capsys: pytest.CaptureFixture[str], key: str | None, line: str
) -> None:
    config_report = ConfigReport(
        problems=(
            ConfigProblem(file_path=PurePath("/srv/c.yml"), key=key, message="list expected"),
        )
    )
    config_validator = FakeConfigValidator(config_report)

    assert _command_line(config_validator=config_validator).run(["validate-config"]) == 1

    assert capsys.readouterr() == ("", line)


def test_validate_config_prints_one_line_per_problem_of_every_file(
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_report = ConfigReport(
        problems=(
            ConfigProblem(file_path=PurePath("/srv/c.yml"), key="a", message="list expected"),
            ConfigProblem(file_path=PurePath("/srv/c.yml"), key="b", message="text expected"),
            ConfigProblem(file_path=PurePath("/srv/t.yml"), key=None, message="not UTF-8"),
        )
    )
    config_validator = FakeConfigValidator(config_report)

    assert _command_line(config_validator=config_validator).run(["validate-config"]) == 1

    assert capsys.readouterr() == (
        "",
        "Invalid config: /srv/c.yml: a: list expected\n"
        "Invalid config: /srv/c.yml: b: text expected\n"
        "Invalid config: /srv/t.yml: not UTF-8\n",
    )


@pytest.mark.parametrize(("is_healthy", "exit_code"), [(True, 0), (False, 1)])
def test_health_checks_the_node_only_and_exits_zero_when_healthy(
    *, is_healthy: bool, exit_code: int
) -> None:
    crawler_runner = FakeCrawlerRunner()
    health_checker = FakeHealthChecker(is_healthy=is_healthy)

    assert _command_line(crawler_runner, health_checker=health_checker).run(["health"]) == exit_code

    assert health_checker.checks == 1
    assert crawler_runner.crawled_paths == []


def test_the_bare_invocation_is_refused_with_a_usage_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 4.x ran the crawler without a subcommand; v5 names it.
    crawler_runner = FakeCrawlerRunner()

    with pytest.raises(SystemExit) as exit_info:
        _command_line(crawler_runner=crawler_runner).run(["--config", "deploy/crawler.yml"])

    assert exit_info.value.code == 2
    assert capsys.readouterr().err.startswith("usage: p2pwatch ")
    assert crawler_runner.crawled_paths == []


def test_the_help_lists_the_subcommands_and_names_no_observer_mode(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().run(["--help"])

    help_text = capsys.readouterr().out
    assert exit_info.value.code == 0
    assert "{crawl,validate-config,merge,health}" in help_text
    assert "observer" not in help_text  # the config says ``download.enabled``


@pytest.mark.parametrize(
    "argv", [["crawl"], ["validate-config"], ["merge", "--output", "out.db", "a.db"], ["health"]]
)
def test_every_subcommand_logs_at_info_with_its_logger_name(argv: list[str]) -> None:
    root_logger = logging.Logger("root")

    _command_line(root_logger=root_logger).run(argv)

    [handler] = root_logger.handlers
    assert handler.formatter is not None
    assert handler.formatter._fmt == "%(asctime)s %(levelname)s %(name)s %(message)s"
    assert root_logger.level == logging.INFO


def test_a_root_logger_with_a_handler_is_left_as_it_is() -> None:
    # As ``logging.basicConfig``: what configured the root logger first wins.
    root_logger = logging.Logger("root", logging.WARNING)
    handler = logging.NullHandler()
    root_logger.addHandler(handler)

    _command_line(root_logger=root_logger).run(["crawl"])

    assert root_logger.handlers == [handler]
    assert root_logger.level == logging.WARNING


_A = _CWD / "a.db"
_B = PurePath("/data/b.db")
_OUT = _CWD / "out.db"


@pytest.mark.parametrize(
    ("options", "destination"),
    [
        (["--output", "out.db"], NewCatalog(path=_CWD / "out.db", force=False)),
        (["-o", "/data/out.db", "--force"], NewCatalog(path=PurePath("/data/out.db"), force=True)),
        (["--into", "a.db"], ListedSourceCatalog(path=_A)),
    ],
)
def test_merge_merges_the_catalogs_given_into_the_destination_given_relative_ones_under_cwd(
    *, options: list[str], destination: NewCatalog | ListedSourceCatalog
) -> None:
    catalog_merger = FakeCatalogMerger()

    assert (
        _command_line(catalog_merger=catalog_merger).run(["merge", *options, "a.db", "/data/b.db"])
        == 0
    )

    assert catalog_merger.merges == [([_A, _B], destination)]


def test_merge_refuses_force_with_into(capsys: pytest.CaptureFixture[str]) -> None:
    catalog_merger = FakeCatalogMerger()

    argv = ["merge", "--into", "a.db", "--force", "a.db", "b.db"]
    assert _command_line(catalog_merger=catalog_merger).run(argv) == 2

    assert capsys.readouterr().err == "Merge failed: --force makes no sense with --into\n"
    assert catalog_merger.merges == []


@pytest.mark.parametrize(
    "options", [["--output", "out.db", "--into", "a.db"], []], ids=["both", "neither"]
)
def test_merge_takes_exactly_one_destination(options: list[str]) -> None:
    catalog_merger = FakeCatalogMerger()

    with pytest.raises(SystemExit) as exit_info:
        _command_line(catalog_merger=catalog_merger).run(["merge", *options, "a.db"])

    assert exit_info.value.code == 2
    assert catalog_merger.merges == []


def test_merge_reports_a_refused_merge(capsys: pytest.CaptureFixture[str]) -> None:
    catalog_merger = FakeCatalogMerger(MergeError("source catalog not found: b.db"))

    argv = ["merge", "--output", "out.db", "a.db", "b.db"]
    assert _command_line(catalog_merger=catalog_merger).run(argv) == 2

    assert capsys.readouterr().err == "Merge failed: source catalog not found: b.db\n"


@pytest.mark.parametrize(
    ("destination", "hint"),
    [
        (["--output", "out.db"], f" (go on with --into {_OUT} {_OUT} and the sources not merged)"),
        (["--into", "a.db"], ""),
    ],
    ids=["output", "into"],
)
def test_merge_points_an_output_a_merge_failed_after_earlier_sources_at_into(
    *, capsys: pytest.CaptureFixture[str], destination: list[str], hint: str
) -> None:
    catalog_merger = FakeCatalogMerger(PartialMergeError("copy of b.db failed at files: refused"))

    argv = ["merge", *destination, "a.db", "b.db"]
    assert _command_line(catalog_merger=catalog_merger).run(argv) == 2

    assert capsys.readouterr().err == (
        f"Merge failed: copy of b.db failed at files: refused{hint}\n"
    )


def test_merge_points_an_output_that_is_a_source_at_into(
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalog_merger = FakeCatalogMerger(OutputIsSourceError(_A))

    argv = ["merge", "--output", "a.db", "a.db", "b.db"]
    assert _command_line(catalog_merger=catalog_merger).run(argv) == 2

    assert capsys.readouterr().err == (
        f"Merge failed: output is one of the source catalogs: {_A} (merge into it with --into)\n"
    )


def test_merge_help_names_the_catalogs_and_keeps_them_append_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A bare "source" is a peer sharing a file everywhere else in p2pwatch.
    with pytest.raises(SystemExit):
        _command_line().run(["merge", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert "CATALOG [CATALOG ...]" in help_text
    assert "one of the listed source catalogs" in help_text
    assert "append-only preserved" in help_text
