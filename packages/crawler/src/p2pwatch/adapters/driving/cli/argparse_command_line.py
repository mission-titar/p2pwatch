"""The command line: parses a subcommand, then turns its outcome into lines and an exit code."""

import argparse
import logging
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import PurePath
from typing import Protocol

from p2pwatch.application.ports.driving.check_health_use_case import CheckHealthUseCase
from p2pwatch.application.ports.driving.merge_catalogs_use_case import (
    ListedSourceCatalog,
    MergeCatalogsUseCase,
    NewCatalog,
)
from p2pwatch.application.ports.driving.validate_config_use_case import ValidateConfigUseCase
from p2pwatch.domain.config_defaults import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_MATCHER_PATH,
    DEFAULT_TARGETS_PATH,
)
from p2pwatch.domain.config_problem import ConfigProblem
from p2pwatch.domain.held_database_error import HeldDatabaseError
from p2pwatch.domain.invalid_config import InvalidConfigError
from p2pwatch.domain.merge_error import MergeError, OutputIsSourceError, PartialMergeError
from p2pwatch.domain.out_of_space_error import OutOfSpaceError
from p2pwatch.domain.refused_database_error import RefusedDatabaseError
from p2pwatch.domain.shutdown_deadline_error import ShutdownDeadlineError

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_logger = logging.getLogger(__name__)


class CwdResolver(Protocol):
    def __call__(self, path: str | PurePath, /) -> PurePath: ...


def _add_config_options(parser: argparse.ArgumentParser, *, under_cwd: CwdResolver) -> None:
    parser.add_argument("--config", type=under_cwd, default=under_cwd(DEFAULT_CONFIG_PATH))
    parser.add_argument("--targets", type=under_cwd, default=under_cwd(DEFAULT_TARGETS_PATH))
    parser.add_argument("--matcher", type=under_cwd, default=under_cwd(DEFAULT_MATCHER_PATH))


def _configure_logging(root_logger: logging.Logger) -> None:
    """``logging.basicConfig`` on ``root_logger``: left as it is once it has a handler."""
    if root_logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)


def _add_merge_options(parser: argparse.ArgumentParser, *, under_cwd: CwdResolver) -> None:
    parser.add_argument(
        "source_catalogs",
        metavar="CATALOG",
        nargs="+",
        type=under_cwd,
        help="1..N catalog.db files to merge (≥ 1).",
    )
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument(
        "--output",
        "-o",
        type=under_cwd,
        help="FRESH output file (refused if it exists, unless --force).",
    )
    destination.add_argument(
        "--into",
        type=under_cwd,
        help="Destination = one of the listed source catalogs (merged into it).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow an existing --output (idempotent append, never truncate).",
    )


def _problem_line(problem: ConfigProblem) -> str:
    """``<file>: <key>: <message>``, or ``<file>: <message>`` for a problem naming no key."""
    if problem.key is None:
        return f"{problem.file_path}: {problem.message}"
    return f"{problem.file_path}: {problem.key}: {problem.message}"


@dataclass(frozen=True, kw_only=True)
class CrawlArguments:
    """``crawl``'s three config files."""

    config_path: PurePath
    targets_path: PurePath
    matcher_path: PurePath


@dataclass(frozen=True, kw_only=True)
class ValidateConfigArguments:
    """``validate-config``'s three config files."""

    config_path: PurePath
    targets_path: PurePath
    matcher_path: PurePath


@dataclass(frozen=True, kw_only=True)
class MergeArguments:
    """``merge``'s catalogs and its destination, ``into`` when it is one of them."""

    source_catalogs: tuple[PurePath, ...]
    destination: PurePath
    into: bool
    force: bool


@dataclass(frozen=True, kw_only=True)
class HealthArguments:
    """``health``, which takes none."""


@dataclass(kw_only=True)
class ExitStatus:
    """The exit code of the crawl run in ``exit_status_of_crawl``'s block, read after it."""

    code: int = 0


class ArgparseCommandLine:
    """``crawl``, ``validate-config``, ``merge`` and ``health``; a relative path, the config's
    default ones included, is taken under ``cwd``."""

    def __init__(self, *, root_logger: logging.Logger, cwd: PurePath) -> None:
        self._root_logger = root_logger
        self._cwd = cwd

    def parse_arguments(
        self, argv: Sequence[str]
    ) -> CrawlArguments | ValidateConfigArguments | MergeArguments | HealthArguments:
        """The subcommand ``argv`` names, with its arguments; argparse exits on a refused one."""
        parser = argparse.ArgumentParser(prog="p2pwatch", description="eMule crawler")
        subparsers = parser.add_subparsers(dest="command", required=True)
        _add_config_options(
            subparsers.add_parser("crawl", help="crawl the eMule network until stopped"),
            under_cwd=self._under_cwd,
        )
        _add_config_options(
            subparsers.add_parser(
                "validate-config", help="load and check the config, start nothing"
            ),
            under_cwd=self._under_cwd,
        )
        _add_merge_options(
            subparsers.add_parser(
                "merge",
                help="merge catalogs into one",
                description="Merge N catalog.db into one (idempotent, append-only preserved).",
            ),
            under_cwd=self._under_cwd,
        )
        subparsers.add_parser("health", help="exit 0 when the webui's /health answers 200, else 1")
        args = parser.parse_args(argv)
        if args.command == "health":
            return HealthArguments()
        if args.command == "crawl":
            return CrawlArguments(
                config_path=args.config, targets_path=args.targets, matcher_path=args.matcher
            )
        if args.command == "validate-config":
            return ValidateConfigArguments(
                config_path=args.config, targets_path=args.targets, matcher_path=args.matcher
            )
        return MergeArguments(
            source_catalogs=tuple(args.source_catalogs),
            destination=args.output if args.into is None else args.into,
            into=args.into is not None,
            force=args.force,
        )

    def _under_cwd(self, path: str | PurePath) -> PurePath:
        """``path`` under ``cwd``, or as it is when absolute."""
        return self._cwd / path

    @contextmanager
    def exit_status_of_crawl(self) -> Iterator[ExitStatus]:
        """Wraps the crawl's run: a refused start gives its line on stderr and exit 1, the
        shutdown deadline's firing its line and exit 0; any other error escapes as a crash."""
        _configure_logging(self._root_logger)
        exit_status = ExitStatus()
        try:
            yield exit_status
        except InvalidConfigError as error:
            for problem in error.problems:
                line = _problem_line(problem)
                print(f"Invalid config, refusing to start: {line}", file=sys.stderr, flush=True)
            exit_status.code = 1
        except OutOfSpaceError as error:
            print(f"Out of disk space, refusing to start: {error}", file=sys.stderr, flush=True)
            exit_status.code = 1
        except HeldDatabaseError as error:
            print(f"Database in use, refusing to start: {error}", file=sys.stderr, flush=True)
            exit_status.code = 1
        except RefusedDatabaseError as error:
            _logger.debug("database refused, its trace:", exc_info=error)
            print(f"Database refused, refusing to start: {error}", file=sys.stderr, flush=True)
            exit_status.code = 1
        except ShutdownDeadlineError:
            # The deadline firing is the crawler keeping its promise not to hang; any other
            # ``TimeoutError`` escapes, and exits non-zero like any crash.
            print(
                "Shutdown deadline elapsed: exiting on the bound rather than hanging.",
                file=sys.stderr,
                flush=True,
            )

    def validate_config(
        self, arguments: ValidateConfigArguments, *, validate_config_use_case: ValidateConfigUseCase
    ) -> int:
        """Prints the config's problems, one line each, or its validity; exit 1 on a problem."""
        _configure_logging(self._root_logger)
        config_report = validate_config_use_case.validate_config(
            config_path=arguments.config_path,
            targets_path=arguments.targets_path,
            matcher_path=arguments.matcher_path,
        )
        for problem in config_report.problems:
            print(f"Invalid config: {_problem_line(problem)}", file=sys.stderr, flush=True)
        if config_report.problems:
            return 1
        print("Config valid", flush=True)
        return 0

    def merge(
        self, arguments: MergeArguments, *, merge_catalogs_use_case: MergeCatalogsUseCase
    ) -> int:
        """Merges the catalogs into the destination; a refused merge prints its line, exit 2."""
        _configure_logging(self._root_logger)
        destination: NewCatalog | ListedSourceCatalog
        if not arguments.into:
            destination = NewCatalog(path=arguments.destination, force=arguments.force)
        elif arguments.force:
            print("Merge failed: --force makes no sense with --into", file=sys.stderr, flush=True)
            return 2
        else:
            destination = ListedSourceCatalog(path=arguments.destination)
        try:
            merge_catalogs_use_case.merge_catalogs(
                arguments.source_catalogs, destination=destination
            )
        except OutputIsSourceError as error:
            print(
                f"Merge failed: output is one of the source catalogs: {error.output}"
                " (merge into it with --into)",
                file=sys.stderr,
                flush=True,
            )
            return 2
        except PartialMergeError as error:
            hint = ""
            if isinstance(destination, NewCatalog):
                output = destination.path
                hint = f" (go on with --into {output} {output} and the sources not merged)"
            print(f"Merge failed: {error}{hint}", file=sys.stderr, flush=True)
            return 2
        except MergeError as error:
            print(f"Merge failed: {error}", file=sys.stderr, flush=True)
            return 2
        return 0

    def health(self, check_health_use_case: CheckHealthUseCase) -> int:
        """Exit 0 when the node's webui answers healthy, else 1."""
        _configure_logging(self._root_logger)
        return 0 if check_health_use_case.check_health() else 1
