"""The command line: each subcommand parsed, its refusals turned into lines and exit codes."""

import logging

import pytest

from p2pwatch_amule.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    BootArguments,
    HealthArguments,
    PortSyncArguments,
)
from p2pwatch_amule.domain.identifiers import Gid, Uid
from p2pwatch_amule.domain.settings import BootSettings
from p2pwatch_amule.domain.settings_error import SettingsError
from tests.fakes.application.services.fake_boot_container_use_case import FakeBootContainerUseCase
from tests.fakes.application.services.fake_check_api_health_use_case import (
    FakeCheckApiHealthUseCase,
)

_ENV = {
    "PUID": "1000",
    "PGID": "1001",
    "AMULE_EC_PASSWORD": "hunter2",
    "AMULE_API_PASSWORD": "s3cret",
}


def _command_line(root_logger: logging.Logger | None = None) -> ArgparseCommandLine:
    return ArgparseCommandLine(root_logger=root_logger or logging.Logger("root"))


@pytest.mark.parametrize(
    ("argv", "arguments"),
    [
        (["boot"], BootArguments()),
        (["port-sync"], PortSyncArguments()),
        (["health"], HealthArguments()),
    ],
)
def test_each_subcommand_is_parsed_alone(
    *, argv: list[str], arguments: BootArguments | PortSyncArguments | HealthArguments
) -> None:
    assert _command_line().parse_arguments(argv) == arguments


def test_boot_hands_the_use_case_the_settings_its_variables_give() -> None:
    boot_container_use_case = FakeBootContainerUseCase()

    exit_code = _command_line().boot(
        {**_ENV, "PORT_SYNC": "on"}, boot_container_use_case=boot_container_use_case
    )

    assert exit_code == 0
    assert boot_container_use_case.boot_settings == [
        BootSettings(
            uid=Uid(1000),
            gid=Gid(1001),
            ec_password="hunter2",
            api_password="s3cret",
            port_sync_enabled=True,
        )
    ]


@pytest.mark.parametrize(
    ("variables", "line"),
    [
        ({"PUID": ""}, "PUID is required"),
        (
            {"AMULE_API_PASSWORD": "s3cret\n"},
            "AMULE_API_PASSWORD must not contain a control character",
        ),
        (
            {"PORT_SYNC": "on", "GLUETUN_CONTROL_URL": "gluetun"},
            "GLUETUN_CONTROL_URL must be an http or https URL with a host, got 'gluetun'",
        ),
    ],
)
def test_a_refused_boot_variable_is_printed_alone_returns_one_and_boots_nothing(
    *, variables: dict[str, str], line: str, capsys: pytest.CaptureFixture[str]
) -> None:
    boot_container_use_case = FakeBootContainerUseCase()

    exit_code = _command_line().boot(
        {**_ENV, **variables}, boot_container_use_case=boot_container_use_case
    )

    assert exit_code == 1
    assert capsys.readouterr().err == f"{line}\n"
    assert boot_container_use_case.boot_settings == []


def test_port_sync_exits_zero_once_its_block_ends() -> None:
    with _command_line().exit_status_of_port_sync() as exit_status:
        pass

    assert exit_status.code == 0


def test_a_variable_port_sync_refuses_is_printed_alone_and_returns_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with _command_line().exit_status_of_port_sync() as exit_status:
        raise SettingsError("PORT_SYNC_POLL_SECONDS must be a positive integer, got '0'")

    assert exit_status.code == 1
    assert capsys.readouterr().err == "PORT_SYNC_POLL_SECONDS must be a positive integer, got '0'\n"


def test_port_sync_lets_a_bug_escape_as_a_crash() -> None:
    with (
        pytest.raises(RuntimeError, match="a bug"),
        _command_line().exit_status_of_port_sync(),
    ):
        raise RuntimeError("a bug")


@pytest.mark.parametrize(("is_healthy", "exit_code"), [(True, 0), (False, 1)])
def test_health_checks_amuleapi_and_exits_zero_when_healthy(
    *, is_healthy: bool, exit_code: int
) -> None:
    check_api_health_use_case = FakeCheckApiHealthUseCase()
    check_api_health_use_case.is_healthy = is_healthy

    assert _command_line().health(check_api_health_use_case) == exit_code

    assert check_api_health_use_case.checks == 1


def test_the_bare_invocation_is_refused_with_a_usage_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments([])

    assert exit_info.value.code == 2
    assert capsys.readouterr().err.startswith("usage: p2pwatch_amule ")


def test_the_help_lists_the_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(["--help"])

    assert exit_info.value.code == 0
    assert "{boot,port-sync,health}" in capsys.readouterr().out


def _assert_logs_at_info_with_its_logger_name(root_logger: logging.Logger) -> None:
    assert len(root_logger.handlers) == 1
    formatter = root_logger.handlers[0].formatter
    assert formatter is not None
    record = logging.makeLogRecord({"name": "p2pwatch.node", "levelname": "INFO", "msg": "ready"})
    assert formatter.format(record) == f"{formatter.formatTime(record)} INFO p2pwatch.node ready"
    assert root_logger.level == logging.INFO


def test_boot_logs_at_info_with_its_logger_name_before_booting() -> None:
    root_logger = logging.Logger("root")
    boot_container_use_case = FakeBootContainerUseCase()
    boot_container_use_case.on_boot = lambda: _assert_logs_at_info_with_its_logger_name(root_logger)

    _command_line(root_logger).boot(_ENV, boot_container_use_case=boot_container_use_case)

    assert len(boot_container_use_case.boot_settings) == 1


def test_health_logs_at_info_with_its_logger_name_before_checking() -> None:
    root_logger = logging.Logger("root")
    check_api_health_use_case = FakeCheckApiHealthUseCase()
    check_api_health_use_case.on_check = lambda: _assert_logs_at_info_with_its_logger_name(
        root_logger
    )

    _command_line(root_logger).health(check_api_health_use_case)

    assert check_api_health_use_case.checks == 1


def test_port_sync_s_block_logs_at_info_with_its_logger_name_from_its_entry() -> None:
    root_logger = logging.Logger("root")

    with _command_line(root_logger).exit_status_of_port_sync():
        _assert_logs_at_info_with_its_logger_name(root_logger)


def test_a_root_logger_with_a_handler_is_left_as_it_is() -> None:
    # As ``logging.basicConfig``: what configured the root logger first wins.
    root_logger = logging.Logger("root", logging.WARNING)
    handler = logging.NullHandler()
    root_logger.addHandler(handler)

    _command_line(root_logger).boot(_ENV, boot_container_use_case=FakeBootContainerUseCase())

    assert root_logger.handlers == [handler]
    assert root_logger.level == logging.WARNING
