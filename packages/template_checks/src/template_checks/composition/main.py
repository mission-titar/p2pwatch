"""``python -m template_checks``'s entry: parses the command line, then builds and runs the
subcommand it names."""

from collections.abc import Sequence
from pathlib import PurePath
from typing import assert_never

from template_checks.adapters.driven.filesystem_template_reader import FilesystemTemplateReader
from template_checks.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    LogicFreeArguments,
    TemplateAttributesArguments,
)
from template_checks.application.services.check_logic_free_service import CheckLogicFreeService
from template_checks.application.services.list_template_attributes_service import (
    ListTemplateAttributesService,
)


def main(argv: Sequence[str], *, cwd: PurePath) -> int:
    """Runs the subcommand ``argv`` names, a relative path under ``cwd``."""
    command_line = ArgparseCommandLine(cwd=cwd)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case LogicFreeArguments():
            return command_line.logic_free(
                arguments,
                check_logic_free_use_case=CheckLogicFreeService(
                    template_reader=FilesystemTemplateReader()
                ),
            )
        case TemplateAttributesArguments():
            return command_line.template_attributes(
                arguments,
                list_template_attributes_use_case=ListTemplateAttributesService(
                    template_reader=FilesystemTemplateReader()
                ),
            )
        case _:
            assert_never(arguments)  # pragma: no cover
