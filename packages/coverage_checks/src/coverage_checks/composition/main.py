"""``python -m coverage_checks``'s entry: parses the command line, then builds and runs the
subcommand it names."""

from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import assert_never

from coverage_checks.adapters.driven.coverage_py_test_coverage_reader import (
    CoveragePyTestCoverageReader,
)
from coverage_checks.adapters.driven.filesystem_package_tree_reader import (
    FilesystemPackageTreeReader,
)
from coverage_checks.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    UnitCoverageArguments,
)
from coverage_checks.application.services.check_unit_coverage_service import (
    CheckUnitCoverageService,
)


def main(argv: Sequence[str], *, cwd: Path, temporary_directory: Path) -> int:
    """Runs the subcommand ``argv`` names on the package whose directory is ``cwd``, coverage.py's
    report in ``temporary_directory``."""
    command_line = ArgparseCommandLine(package_name=cwd.name)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case UnitCoverageArguments():
            # The report directory lives for the one check, removed even when it fails.
            with TemporaryDirectory(dir=temporary_directory) as report_directory:
                return command_line.unit_coverage(
                    CheckUnitCoverageService(
                        package_tree_reader=FilesystemPackageTreeReader(package_directory=cwd),
                        test_coverage_reader=CoveragePyTestCoverageReader(
                            package_directory=cwd,
                            # where pytest-cov records, run in the package's directory
                            data_file=cwd / ".coverage",
                            report_directory=Path(report_directory),
                        ),
                    )
                )
        case _:
            assert_never(arguments)  # pragma: no cover
