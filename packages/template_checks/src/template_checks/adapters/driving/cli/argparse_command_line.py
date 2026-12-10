"""The command line: parses a subcommand, then prints its check's outcome and its exit code."""

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath

from template_checks.application.ports.driving.check_logic_free_use_case import (
    CheckLogicFreeUseCase,
)
from template_checks.application.ports.driving.list_template_attributes_use_case import (
    ListTemplateAttributesUseCase,
)
from template_checks.domain.broken_input_error import BrokenInputError
from template_checks.domain.logic_constructs import FilteredLoop, LogicConstruct


@dataclass(frozen=True, kw_only=True)
class LogicFreeArguments:
    """``logic-free``'s templates directory."""

    templates_directory: PurePath


@dataclass(frozen=True, kw_only=True)
class TemplateAttributesArguments:
    """``template-attributes``'s templates directory."""

    templates_directory: PurePath


class ArgparseCommandLine:
    """``logic-free`` and ``template-attributes``, each over a templates directory. A relative
    path is taken under ``cwd``."""

    def __init__(self, *, cwd: PurePath) -> None:
        self._cwd = cwd

    def parse_arguments(
        self, argv: Sequence[str]
    ) -> LogicFreeArguments | TemplateAttributesArguments:
        """The subcommand ``argv`` names, with its directory; argparse exits on a refused one."""
        parser = argparse.ArgumentParser(
            prog="template_checks", description="keep the webui's Jinja templates logic-free"
        )
        subparsers = parser.add_subparsers(dest="command", required=True)
        logic_free = subparsers.add_parser(
            "logic-free", help="fail on any logic construct in a template"
        )
        template_attributes = subparsers.add_parser(
            "template-attributes", help="print the attribute names the templates read, comma-joined"
        )
        for subparser in (logic_free, template_attributes):
            subparser.add_argument(
                "templates_directory", type=self._under_cwd, help="the templates directory"
            )
        args = parser.parse_args(argv)
        if args.command == "logic-free":
            return LogicFreeArguments(templates_directory=args.templates_directory)
        return TemplateAttributesArguments(templates_directory=args.templates_directory)

    def logic_free(
        self, arguments: LogicFreeArguments, *, check_logic_free_use_case: CheckLogicFreeUseCase
    ) -> int:
        """Prints each problem of the report, exit 1 on any problem or a broken input."""
        try:
            logic_free_report = check_logic_free_use_case.check_logic_free(
                arguments.templates_directory
            )
        except BrokenInputError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        for problem in logic_free_report.problems:
            print(_problem_line(problem))
        return 1 if logic_free_report.problems else 0

    def template_attributes(
        self,
        arguments: TemplateAttributesArguments,
        *,
        list_template_attributes_use_case: ListTemplateAttributesUseCase,
    ) -> int:
        """Prints the attribute names the templates read, sorted and comma-joined; exit 1 on a
        broken input."""
        try:
            template_attribute_listing = list_template_attributes_use_case.list_template_attributes(
                arguments.templates_directory
            )
        except BrokenInputError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(",".join(sorted(template_attribute_listing.template_attributes)))
        return 0

    def _under_cwd(self, path: str) -> PurePath:
        """``path`` under ``cwd``, or as it is when absolute."""
        return self._cwd / path


def _problem_line(logic_construct: LogicConstruct) -> str:
    """The line naming *logic_construct*'s template, its line and the construct."""
    construct = (
        "For with an if filter"
        if isinstance(logic_construct, FilteredLoop)
        else logic_construct.node_type
    )
    location = f"{logic_construct.template_path.as_posix()}:{logic_construct.line_number}"
    return f"{location}: {construct} is not logic-free"
