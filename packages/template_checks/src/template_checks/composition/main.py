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
from template_checks.application.use_cases.check_logic_free import CheckLogicFree
from template_checks.application.use_cases.list_template_attributes import ListTemplateAttributes


def main(argv: Sequence[str], *, cwd: PurePath) -> int:
    """Runs the subcommand ``argv`` names, a relative path under ``cwd``."""
    command_line = ArgparseCommandLine(cwd=cwd)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case LogicFreeArguments():
            return command_line.logic_free(
                arguments,
                logic_free_checker=CheckLogicFree(template_reader=FilesystemTemplateReader()),
            )
        case TemplateAttributesArguments():
            return command_line.template_attributes(
                arguments,
                template_attribute_lister=ListTemplateAttributes(
                    template_reader=FilesystemTemplateReader()
                ),
            )
        case _:
            assert_never(arguments)  # pragma: no cover
