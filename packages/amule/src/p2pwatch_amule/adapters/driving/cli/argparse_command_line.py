"""The command line: parses a subcommand, then turns its outcome into lines and an exit code."""

import argparse
import logging
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

from p2pwatch_amule.application.ports.driving.boot_container_use_case import BootContainerUseCase
from p2pwatch_amule.application.ports.driving.check_api_health_use_case import CheckApiHealthUseCase
from p2pwatch_amule.domain.settings import parse_boot_settings
from p2pwatch_amule.domain.settings_error import SettingsError

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


@dataclass(frozen=True, kw_only=True)
class BootArguments:
    """``boot``, which takes none."""


@dataclass(frozen=True, kw_only=True)
class PortSyncArguments:
    """``port-sync``, which takes none."""


@dataclass(frozen=True, kw_only=True)
class HealthArguments:
    """``health``, which takes none."""


@dataclass(kw_only=True)
class ExitStatus:
    """The exit code of the port-sync run in ``exit_status_of_port_sync``'s block, read after it."""

    code: int = 0


class ArgparseCommandLine:
    """``boot``, ``port-sync`` and ``health``; a refused variable is printed."""

    def __init__(self, *, root_logger: logging.Logger) -> None:
        self._root_logger = root_logger

    def parse_arguments(
        self, argv: Sequence[str]
    ) -> BootArguments | PortSyncArguments | HealthArguments:
        """The subcommand ``argv`` names; argparse exits on a refused one."""
        parser = argparse.ArgumentParser(
            prog="p2pwatch_amule",
            description="aMule's container: boot step, port-sync and health check",
        )
        subparsers = parser.add_subparsers(dest="command", required=True)
        subparsers.add_parser("boot", help="prepare the container, once, as root, before s6")
        subparsers.add_parser(
            "port-sync", help="keep amuled's listen port on gluetun's forwarded port"
        )
        subparsers.add_parser(
            "health", help="exit 0 when amuleapi answers, linked to amuled, else 1"
        )
        args = parser.parse_args(argv)
        if args.command == "boot":
            return BootArguments()
        if args.command == "port-sync":
            return PortSyncArguments()
        return HealthArguments()

    def boot(self, env: Mapping[str, str], *, boot_container_use_case: BootContainerUseCase) -> int:
        """Boots the container on the settings ``env`` gives; a refused variable prints its line,
        exit 1, before any change."""
        _configure_logging(self._root_logger)
        try:
            boot_settings = parse_boot_settings(env)
        except SettingsError as error:
            print(error, file=sys.stderr)
            return 1
        boot_container_use_case.boot_container(boot_settings)
        return 0

    @contextmanager
    def exit_status_of_port_sync(self) -> Iterator[ExitStatus]:
        """Wraps port-sync's run: a refused variable gives its line on stderr and exit 1; any other
        error escapes as a crash."""
        _configure_logging(self._root_logger)
        exit_status = ExitStatus()
        try:
            yield exit_status
        except SettingsError as error:
            print(error, file=sys.stderr)
            exit_status.code = 1

    def health(self, check_api_health_use_case: CheckApiHealthUseCase) -> int:
        """Exit 0 when amuleapi answers, linked to amuled, else 1."""
        _configure_logging(self._root_logger)
        return 0 if check_api_health_use_case.check_api_health() else 1


def _configure_logging(root_logger: logging.Logger) -> None:
    """``logging.basicConfig`` on ``root_logger``: left as it is once it has a handler."""
    if root_logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
