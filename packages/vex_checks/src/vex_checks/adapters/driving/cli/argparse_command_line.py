"""The command line: parses a subcommand, then prints its check's problems and its exit code."""

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import Protocol

from vex_checks.application.ports.driving.check_applied_claims_use_case import (
    CheckAppliedClaimsUseCase,
)
from vex_checks.application.ports.driving.check_claim_coverage_use_case import (
    CheckClaimCoverageUseCase,
)
from vex_checks.application.ports.driving.check_image_claims_use_case import CheckImageClaimsUseCase
from vex_checks.domain.broken_input_error import BrokenInputError
from vex_checks.domain.claim_problem import ClaimProblem


class CwdResolver(Protocol):
    def __call__(self, path: str, /) -> PurePath: ...


def _add_image_options(parser: argparse.ArgumentParser, *, under_cwd: CwdResolver) -> None:
    parser.add_argument(
        "--sbom", type=under_cwd, required=True, help="Syft JSON SBOM of the built image"
    )
    parser.add_argument(
        "--vex", type=under_cwd, required=True, help="OpenVEX document authored for the image"
    )
    parser.add_argument(
        "--sarif", type=under_cwd, help="write the problems as SARIF there instead of printing them"
    )


def _print_problems(
    problems: Sequence[ClaimProblem], *, vex_location: str, sarif_output: PurePath | None
) -> int:
    """Each problem a GitHub ``::error::`` line and exit 1, or, written as SARIF, exit 0."""
    if sarif_output is not None:
        return 0
    for problem in problems:
        print(f"::error::{problem.advisory_id}: {problem.message} ({vex_location})")
    return 1 if problems else 0


@dataclass(frozen=True, kw_only=True)
class ImageClaimsArguments:
    """``image-claims``' SBOM and VEX, and the SARIF file its problems go to instead, if any."""

    sbom_path: PurePath
    vex_path: PurePath
    sarif_path: PurePath | None


@dataclass(frozen=True, kw_only=True)
class AppliedClaimsArguments:
    """``applied-claims``' SBOM and VEX, and the SARIF file its problems go to instead, if any."""

    sbom_path: PurePath
    vex_path: PurePath
    sarif_path: PurePath | None


@dataclass(frozen=True, kw_only=True)
class ClaimCoverageArguments:
    """``claim-coverage``, which takes none."""


class ArgparseCommandLine:
    """``image-claims``, ``applied-claims`` and ``claim-coverage``. A relative path is taken under
    ``cwd``."""

    def __init__(self, *, cwd: PurePath) -> None:
        self._cwd = cwd

    def parse_arguments(
        self, argv: Sequence[str]
    ) -> ImageClaimsArguments | AppliedClaimsArguments | ClaimCoverageArguments:
        """The subcommand ``argv`` names, with its paths; argparse exits on a refused one."""
        parser = argparse.ArgumentParser(
            prog="vex_checks", description="keep our OpenVEX not_affected claims honest"
        )
        subparsers = parser.add_subparsers(dest="command", required=True)
        image_claims = subparsers.add_parser(
            "image-claims", help="check the image claims against the image's SBOM"
        )
        _add_image_options(image_claims, under_cwd=self._under_cwd)
        applied_claims = subparsers.add_parser(
            "applied-claims", help="flag the claims Grype does not report or apply for the image"
        )
        _add_image_options(applied_claims, under_cwd=self._under_cwd)
        subparsers.add_parser(
            "claim-coverage",
            help="check that every claim maps to one image premise or code rule, and back",
        )
        args = parser.parse_args(argv)
        if args.command == "image-claims":
            return ImageClaimsArguments(
                sbom_path=args.sbom, vex_path=args.vex, sarif_path=args.sarif
            )
        if args.command == "applied-claims":
            return AppliedClaimsArguments(
                sbom_path=args.sbom, vex_path=args.vex, sarif_path=args.sarif
            )
        return ClaimCoverageArguments()

    def image_claims(
        self,
        arguments: ImageClaimsArguments,
        *,
        check_image_claims_use_case: CheckImageClaimsUseCase,
    ) -> int:
        """Prints each problem, exit 1 on any, or nothing, exit 0, once the check wrote them as
        SARIF; a broken input prints its line, exit 1."""
        try:
            report = check_image_claims_use_case.check_image_claims(
                arguments.sbom_path, vex_path=arguments.vex_path, sarif_path=arguments.sarif_path
            )
        except BrokenInputError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        return _print_problems(
            report.problems, vex_location=report.vex_location, sarif_output=arguments.sarif_path
        )

    def applied_claims(
        self,
        arguments: AppliedClaimsArguments,
        *,
        check_applied_claims_use_case: CheckAppliedClaimsUseCase,
    ) -> int:
        """Prints each problem, exit 1 on any, or nothing, exit 0, once the check wrote them as
        SARIF; a broken input prints its line, exit 1."""
        try:
            report = check_applied_claims_use_case.check_applied_claims(
                arguments.sbom_path, vex_path=arguments.vex_path, sarif_path=arguments.sarif_path
            )
        except BrokenInputError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        return _print_problems(
            report.problems, vex_location=report.vex_location, sarif_output=arguments.sarif_path
        )

    def claim_coverage(self, check_claim_coverage_use_case: CheckClaimCoverageUseCase) -> int:
        """Prints each problem, exit 1 on any problem or a broken input."""
        try:
            report = check_claim_coverage_use_case.check_claim_coverage()
        except BrokenInputError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        for problem in report.problems:
            print(f"::error::{problem.advisory_id}: {problem.message}")
        return 1 if report.problems else 0

    def _under_cwd(self, path: str) -> PurePath:
        """``path`` under ``cwd``, or as it is when absolute."""
        return self._cwd / path
