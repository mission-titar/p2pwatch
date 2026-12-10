"""``python -m vex_checks``'s entry: parses the command line, then builds and runs the subcommand
it names."""

import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import assert_never

from vex_checks.adapters.driven.filesystem_code_rule_reader import FilesystemCodeRuleReader
from vex_checks.adapters.driven.filesystem_code_scanning_reporter import (
    FilesystemCodeScanningReporter,
)
from vex_checks.adapters.driven.grype_vulnerability_scanner import GrypeVulnerabilityScanner
from vex_checks.adapters.driven.open_vex_reader import OpenVexReader
from vex_checks.adapters.driven.syft_sbom_reader import SyftSbomReader
from vex_checks.adapters.driving.cli.argparse_command_line import (
    AppliedClaimsArguments,
    ArgparseCommandLine,
    ClaimCoverageArguments,
    ImageClaimsArguments,
)
from vex_checks.application.services.check_applied_claims_service import CheckAppliedClaimsService
from vex_checks.application.services.check_claim_coverage_service import CheckClaimCoverageService
from vex_checks.application.services.check_image_claims_service import CheckImageClaimsService
from vex_checks.domain.registry import PREMISES

# Bare, so that the environment's PATH finds it where the workflow installs it.
_GRYPE_EXECUTABLE = "grype"


def main(argv: Sequence[str], *, env: Mapping[str, str], cwd: Path) -> int:
    """Runs the subcommand ``argv`` names on the repository whose root is ``cwd``, in the
    environment ``env``."""
    command_line = ArgparseCommandLine(cwd=cwd)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case ImageClaimsArguments():
            return command_line.image_claims(
                arguments,
                check_image_claims_use_case=CheckImageClaimsService(
                    premises=PREMISES,
                    repository_root=cwd,
                    vex_reader=OpenVexReader(),
                    sbom_reader=SyftSbomReader(),
                    code_scanning_reporter=FilesystemCodeScanningReporter(),
                ),
            )
        case AppliedClaimsArguments():
            return command_line.applied_claims(
                arguments,
                check_applied_claims_use_case=CheckAppliedClaimsService(
                    repository_root=cwd,
                    vulnerability_scanner=GrypeVulnerabilityScanner(
                        grype_executable=_GRYPE_EXECUTABLE, env=env, run_command=subprocess.run
                    ),
                    vex_reader=OpenVexReader(),
                    code_scanning_reporter=FilesystemCodeScanningReporter(),
                ),
            )
        case ClaimCoverageArguments():
            return command_line.claim_coverage(
                CheckClaimCoverageService(
                    premises=PREMISES,
                    vex_paths=tuple(
                        cwd / "security" / f"{image}.vex.openvex.json"
                        for image in ("crawler", "amule")
                    ),
                    vex_reader=OpenVexReader(),
                    code_rule_reader=FilesystemCodeRuleReader(
                        rules_directory=cwd / "packages" / "vex_checks" / "ast-grep" / "rules"
                    ),
                )
            )
        case _:
            assert_never(arguments)  # pragma: no cover
