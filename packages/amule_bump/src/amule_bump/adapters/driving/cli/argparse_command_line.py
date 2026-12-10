"""The command line: parses a subcommand, then prints the bump's outcome and its exit code."""

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import assert_never

from amule_bump.application.ports.driving.bump_amule_use_case import (
    AmuleBump,
    BumpAmuleUseCase,
    PinAheadOfLatest,
    PinIsLatest,
)
from amule_bump.domain.bump_error import BumpError
from amule_bump.domain.dockerfile import DOCKERFILE_PATH
from amule_bump.domain.pull_request_body import PULL_REQUEST_BODY_FILENAME


@dataclass(frozen=True, kw_only=True)
class BumpArguments:
    """``bump``'s Dockerfile, the file its PR body goes to, and whether it writes nothing."""

    dockerfile_path: PurePath
    body_path: PurePath
    dry_run: bool


class ArgparseCommandLine:
    """``bump``, over the Dockerfile it rewrites and the file it writes the PR body to; a
    relative path is taken under ``cwd``, the body's default in ``temporary_directory``."""

    def __init__(self, *, cwd: PurePath, temporary_directory: PurePath) -> None:
        self._cwd = cwd
        self._temporary_directory = temporary_directory

    def parse_arguments(self, argv: Sequence[str]) -> BumpArguments:
        """The subcommand ``argv`` names, with its options; argparse exits on a refused one."""
        parser = argparse.ArgumentParser(
            prog="amule_bump", description="bump the aMule image's pin to upstream's latest release"
        )
        subparsers = parser.add_subparsers(dest="command", required=True)
        bump = subparsers.add_parser(
            "bump", help="rewrite the Dockerfile's pin and write the PR body, if upstream released"
        )
        bump.add_argument("--dockerfile", type=self._under_cwd, default=self._cwd / DOCKERFILE_PATH)
        bump.add_argument(
            "--body-file",
            type=self._under_cwd,
            default=self._temporary_directory / PULL_REQUEST_BODY_FILENAME,
        )
        bump.add_argument(
            "--dry-run",
            action="store_true",
            help="print the new pin and the PR body, write nothing",
        )
        args = parser.parse_args(argv)
        return BumpArguments(
            dockerfile_path=args.dockerfile, body_path=args.body_file, dry_run=args.dry_run
        )

    def bump(self, arguments: BumpArguments, *, bump_amule_use_case: BumpAmuleUseCase) -> int:
        """Prints the bump's outcome, exit 0; a refused bump or a failed I/O prints its line,
        exit 1."""
        try:
            outcome = bump_amule_use_case.bump_amule(
                arguments.dockerfile_path, body_path=arguments.body_path, dry_run=arguments.dry_run
            )
        except (BumpError, OSError) as error:  # OSError covers urllib errors and a missing file
            print(f"error: {error}", file=sys.stderr)
            return 1
        match outcome:
            case PinIsLatest(version=version):
                print(f"aMule {version} is the latest release: nothing to do")
            case PinAheadOfLatest(pinned_version=pinned_version, latest_version=latest_version):
                print(
                    f"latest upstream release {latest_version} is older than the pinned"
                    f" {pinned_version}: nothing to do"
                )
            case AmuleBump(new_pin=new_pin, body=body):
                if arguments.dry_run:
                    print(new_pin.arg_lines())
                    print(f"--- PR body ({len(body)} characters) ---")
                    print(body, end="")
            case _:  # pragma: no cover
                assert_never(outcome)
        return 0

    def _under_cwd(self, path: str) -> PurePath:
        """``path`` under ``cwd``, or as it is when absolute."""
        return self._cwd / path
