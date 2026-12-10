"""The command line: each subcommand parsed, its refusals turned into lines and exit codes."""

import logging
from pathlib import PurePath

import pytest

from p2pwatch.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    CrawlArguments,
    HealthArguments,
    MergeArguments,
    ValidateConfigArguments,
)
from p2pwatch.application.ports.driving.merge_catalogs_use_case import (
    ListedSourceCatalog,
    NewCatalog,
)
from p2pwatch.application.ports.driving.validate_config_use_case import ConfigReport
from p2pwatch.domain.config_problem import ConfigProblem
from p2pwatch.domain.held_database_error import HeldDatabaseError
from p2pwatch.domain.invalid_config import InvalidConfigError
from p2pwatch.domain.merge_error import MergeError, OutputIsSourceError, PartialMergeError
from p2pwatch.domain.out_of_space_error import OutOfSpaceError
from p2pwatch.domain.refused_database_error import RefusedDatabaseError
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError
from tests.fakes.application.services.fake_check_health_use_case import FakeCheckHealthUseCase
from tests.fakes.application.services.fake_merge_catalogs_use_case import FakeMergeCatalogsUseCase
from tests.fakes.application.services.fake_validate_config_use_case import FakeValidateConfigUseCase

_CWD = PurePath("/srv/node")
_DEFAULT_PATHS = (
    _CWD / "deploy" / "crawler.yml",
    _CWD / "deploy" / "targets.yml",
    _CWD / "deploy" / "matcher.yml",
)
_GIVEN_PATHS = (PurePath("/etc/p2pwatch/c.yml"), _CWD / "t.yml", _CWD / "m.yml")
_GIVEN_ARGV = ["--config", "/etc/p2pwatch/c.yml", "--targets", "t.yml", "--matcher", "m.yml"]


def _command_line(root_logger: logging.Logger | None = None) -> ArgparseCommandLine:
    return ArgparseCommandLine(root_logger=root_logger or logging.Logger("root"), cwd=_CWD)


def _parsed[T](argv: list[str], *, kind: type[T]) -> T:
    arguments = _command_line().parse_arguments(argv)
    assert isinstance(arguments, kind)
    return arguments


def _validate_config_arguments(argv: list[str]) -> ValidateConfigArguments:
    return _parsed(["validate-config", *argv], kind=ValidateConfigArguments)


def _merge_arguments(argv: list[str]) -> MergeArguments:
    return _parsed(["merge", *argv], kind=MergeArguments)


def test_crawl_takes_the_paths_given_a_relative_one_under_cwd() -> None:
    config, targets, matcher = _GIVEN_PATHS
    expected = CrawlArguments(config_path=config, targets_path=targets, matcher_path=matcher)

    assert _command_line().parse_arguments(["crawl", *_GIVEN_ARGV]) == expected


def test_crawl_defaults_to_the_deploy_directory_under_the_working_directory_given() -> None:
    config, targets, matcher = _DEFAULT_PATHS
    expected = CrawlArguments(config_path=config, targets_path=targets, matcher_path=matcher)

    assert _command_line().parse_arguments(["crawl"]) == expected


def test_crawl_exits_zero_once_its_block_ends() -> None:
    with _command_line().exit_status_of_crawl() as exit_status:
        pass

    assert exit_status.code == 0


def test_crawl_refuses_to_start_with_one_line_per_problem_of_the_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    problems = (
        ConfigProblem(file_path=PurePath("/srv/c.yml"), key="search", message="missing"),
        ConfigProblem(file_path=PurePath("/srv/m.yml"), key=None, message="'rules' section"),
    )

    with _command_line().exit_status_of_crawl() as exit_status:
        raise InvalidConfigError(problems)

    assert exit_status.code == 1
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

    with _command_line().exit_status_of_crawl() as exit_status:
        raise refusal

    assert exit_status.code == 1
    assert capsys.readouterr().err == f"Out of disk space, refusing to start: {refusal}\n"


def test_crawl_refuses_to_start_on_a_database_another_process_holds_in_one_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with _command_line().exit_status_of_crawl() as exit_status:
        raise HeldDatabaseError("/data/catalog.db is held by another process")

    assert exit_status.code == 1
    assert capsys.readouterr().err == (
        "Database in use, refusing to start: /data/catalog.db is held by another process\n"
    )


def test_crawl_refuses_a_database_it_cannot_open_in_one_line_its_trace_logged_at_debug(
    *, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    refusal = RefusedDatabaseError("file is not a database", path=PurePath("/data/catalog.db"))

    with (
        caplog.at_level(logging.DEBUG, logger="p2pwatch.adapters.driving.cli"),
        _command_line().exit_status_of_crawl() as exit_status,
    ):
        raise refusal

    assert exit_status.code == 1
    assert capsys.readouterr().err == (
        "Database refused, refusing to start: file is not a database (/data/catalog.db)\n"
    )
    assert [(record.levelno, record.exc_info) for record in caplog.records] == [
        (logging.DEBUG, (RefusedDatabaseError, refusal, refusal.__traceback__))
    ]


def test_crawl_exits_zero_when_the_shutdown_deadline_fires(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The bound firing is the crawler keeping its promise not to hang, not a crash.
    with _command_line().exit_status_of_crawl() as exit_status:
        raise ShutdownDeadlineError("cut after 10 s")

    assert exit_status.code == 0
    assert "Shutdown deadline elapsed" in capsys.readouterr().err


def test_crawl_lets_a_timeout_error_of_the_startup_escape_as_a_crash() -> None:
    with (
        pytest.raises(TimeoutError, match="an amuleapi bug"),
        _command_line().exit_status_of_crawl(),
    ):
        raise TimeoutError("an amuleapi bug")


def test_validate_config_validates_the_paths_given_under_cwd(
    capsys: pytest.CaptureFixture[str],
) -> None:
    validate_config_use_case = FakeValidateConfigUseCase()
    arguments = _validate_config_arguments(_GIVEN_ARGV)

    assert (
        _command_line().validate_config(
            arguments, validate_config_use_case=validate_config_use_case
        )
        == 0
    )

    assert validate_config_use_case.validated_paths == [_GIVEN_PATHS]
    assert capsys.readouterr().out == "Config valid\n"


def test_validate_config_defaults_to_the_deploy_directory_under_the_working_directory_given() -> (
    None
):
    validate_config_use_case = FakeValidateConfigUseCase()
    arguments = _validate_config_arguments([])

    assert (
        _command_line().validate_config(
            arguments, validate_config_use_case=validate_config_use_case
        )
        == 0
    )

    assert validate_config_use_case.validated_paths == [_DEFAULT_PATHS]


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
    validate_config_use_case = FakeValidateConfigUseCase(config_report)
    arguments = _validate_config_arguments([])

    assert (
        _command_line().validate_config(
            arguments, validate_config_use_case=validate_config_use_case
        )
        == 1
    )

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
    validate_config_use_case = FakeValidateConfigUseCase(config_report)
    arguments = _validate_config_arguments([])

    assert (
        _command_line().validate_config(
            arguments, validate_config_use_case=validate_config_use_case
        )
        == 1
    )

    assert capsys.readouterr() == (
        "",
        "Invalid config: /srv/c.yml: a: list expected\n"
        "Invalid config: /srv/c.yml: b: text expected\n"
        "Invalid config: /srv/t.yml: not UTF-8\n",
    )


def test_health_takes_no_argument() -> None:
    assert _command_line().parse_arguments(["health"]) == HealthArguments()


@pytest.mark.parametrize(("is_healthy", "exit_code"), [(True, 0), (False, 1)])
def test_health_checks_the_node_and_exits_zero_when_healthy(
    *, is_healthy: bool, exit_code: int
) -> None:
    check_health_use_case = FakeCheckHealthUseCase(is_healthy=is_healthy)

    assert _command_line().health(check_health_use_case) == exit_code

    assert check_health_use_case.checks == 1


def test_the_bare_invocation_is_refused_with_a_usage_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 4.x ran the crawler without a subcommand; v5 names it.
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(["--config", "deploy/crawler.yml"])

    assert exit_info.value.code == 2
    assert capsys.readouterr().err.startswith("usage: p2pwatch ")


def test_the_help_lists_the_subcommands_and_names_no_observer_mode(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(["--help"])

    help_text = capsys.readouterr().out
    assert exit_info.value.code == 0
    assert "{crawl,validate-config,merge,health}" in help_text
    assert "observer" not in help_text  # the config says ``download.enabled``


def _crawl_nothing(command_line: ArgparseCommandLine) -> None:
    with command_line.exit_status_of_crawl():
        pass


def _assert_logs_at_info_with_its_logger_name(root_logger: logging.Logger) -> None:
    assert len(root_logger.handlers) == 1
    formatter = root_logger.handlers[0].formatter
    assert formatter is not None
    record = logging.makeLogRecord({"name": "p2pwatch.node", "levelname": "INFO", "msg": "ready"})
    assert formatter.format(record) == f"{formatter.formatTime(record)} INFO p2pwatch.node ready"
    assert root_logger.level == logging.INFO


def test_validate_config_logs_at_info_with_its_logger_name_before_validating() -> None:
    root_logger = logging.Logger("root")
    validate_config_use_case = FakeValidateConfigUseCase()
    validate_config_use_case.on_validation = lambda: _assert_logs_at_info_with_its_logger_name(
        root_logger
    )

    _command_line(root_logger).validate_config(
        _validate_config_arguments([]), validate_config_use_case=validate_config_use_case
    )

    assert len(validate_config_use_case.validated_paths) == 1


def test_merge_logs_at_info_with_its_logger_name_before_merging() -> None:
    root_logger = logging.Logger("root")
    merge_catalogs_use_case = FakeMergeCatalogsUseCase()
    merge_catalogs_use_case.on_merge = lambda: _assert_logs_at_info_with_its_logger_name(
        root_logger
    )
    arguments = MergeArguments(
        source_catalogs=(_CWD / "a.db",), destination=_CWD / "out.db", into=False, force=False
    )

    _command_line(root_logger).merge(arguments, merge_catalogs_use_case=merge_catalogs_use_case)

    assert len(merge_catalogs_use_case.merges) == 1


def test_health_logs_at_info_with_its_logger_name_before_checking() -> None:
    root_logger = logging.Logger("root")
    check_health_use_case = FakeCheckHealthUseCase()
    check_health_use_case.on_check = lambda: _assert_logs_at_info_with_its_logger_name(root_logger)

    _command_line(root_logger).health(check_health_use_case)

    assert check_health_use_case.checks == 1


def test_the_crawl_s_block_logs_at_info_with_its_logger_name_from_its_entry() -> None:
    root_logger = logging.Logger("root")

    with _command_line(root_logger).exit_status_of_crawl():
        _assert_logs_at_info_with_its_logger_name(root_logger)


def test_a_root_logger_with_a_handler_is_left_as_it_is() -> None:
    # As ``logging.basicConfig``: what configured the root logger first wins.
    root_logger = logging.Logger("root", logging.WARNING)
    handler = logging.NullHandler()
    root_logger.addHandler(handler)

    _crawl_nothing(_command_line(root_logger))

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
    merge_catalogs_use_case = FakeMergeCatalogsUseCase()
    arguments = _merge_arguments([*options, "a.db", "/data/b.db"])

    assert _command_line().merge(arguments, merge_catalogs_use_case=merge_catalogs_use_case) == 0

    assert merge_catalogs_use_case.merges == [([_A, _B], destination)]


def test_merge_refuses_force_with_into(capsys: pytest.CaptureFixture[str]) -> None:
    merge_catalogs_use_case = FakeMergeCatalogsUseCase()
    arguments = _merge_arguments(["--into", "a.db", "--force", "a.db", "b.db"])

    assert _command_line().merge(arguments, merge_catalogs_use_case=merge_catalogs_use_case) == 2

    assert capsys.readouterr().err == "Merge failed: --force makes no sense with --into\n"
    assert merge_catalogs_use_case.merges == []


@pytest.mark.parametrize(
    "options", [["--output", "out.db", "--into", "a.db"], []], ids=["both", "neither"]
)
def test_merge_takes_exactly_one_destination(options: list[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(["merge", *options, "a.db"])

    assert exit_info.value.code == 2


def test_merge_reports_a_refused_merge(capsys: pytest.CaptureFixture[str]) -> None:
    merge_catalogs_use_case = FakeMergeCatalogsUseCase(MergeError("source catalog not found: b.db"))
    arguments = _merge_arguments(["--output", "out.db", "a.db", "b.db"])

    assert _command_line().merge(arguments, merge_catalogs_use_case=merge_catalogs_use_case) == 2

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
    merge_catalogs_use_case = FakeMergeCatalogsUseCase(
        PartialMergeError("copy of b.db failed at files: refused")
    )
    arguments = _merge_arguments([*destination, "a.db", "b.db"])

    assert _command_line().merge(arguments, merge_catalogs_use_case=merge_catalogs_use_case) == 2

    assert capsys.readouterr().err == (
        f"Merge failed: copy of b.db failed at files: refused{hint}\n"
    )


def test_merge_points_an_output_that_is_a_source_at_into(
    capsys: pytest.CaptureFixture[str],
) -> None:
    merge_catalogs_use_case = FakeMergeCatalogsUseCase(OutputIsSourceError(_A))
    arguments = _merge_arguments(["--output", "a.db", "a.db", "b.db"])

    assert _command_line().merge(arguments, merge_catalogs_use_case=merge_catalogs_use_case) == 2

    assert capsys.readouterr().err == (
        f"Merge failed: output is one of the source catalogs: {_A} (merge into it with --into)\n"
    )


def test_merge_help_names_the_catalogs_and_keeps_them_append_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A bare "source" is a peer sharing a file everywhere else in p2pwatch.
    with pytest.raises(SystemExit):
        _command_line().parse_arguments(["merge", "--help"])

    help_text = " ".join(capsys.readouterr().out.split())
    assert "CATALOG [CATALOG ...]" in help_text
    assert "one of the listed source catalogs" in help_text
    assert "append-only preserved" in help_text
