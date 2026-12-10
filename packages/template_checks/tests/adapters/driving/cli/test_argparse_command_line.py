"""The command line: one subcommand per check, over a templates directory taken under ``cwd``."""

from pathlib import PurePath

import pytest

from template_checks.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    LogicFreeArguments,
    TemplateAttributesArguments,
)
from template_checks.domain.broken_input_error import BrokenInputError
from template_checks.domain.logic_constructs import FilteredLoop, RefusedNode
from tests.fakes.application.services.fake_check_logic_free_use_case import (
    FakeCheckLogicFreeUseCase,
)
from tests.fakes.application.services.fake_list_template_attributes_use_case import (
    FakeListTemplateAttributesUseCase,
)

_CWD = PurePath("/work")
_TEMPLATES_DIRECTORY = PurePath("/work/templates")
_BROKEN_INPUT = BrokenInputError("page.html:2: Encountered unknown tag 'elif'.")


def _command_line() -> ArgparseCommandLine:
    return ArgparseCommandLine(cwd=_CWD)


def test_logic_free_takes_its_templates_directory_under_the_cwd() -> None:
    assert _command_line().parse_arguments(["logic-free", "templates"]) == LogicFreeArguments(
        templates_directory=_TEMPLATES_DIRECTORY
    )


def test_template_attributes_takes_its_templates_directory_under_the_cwd() -> None:
    assert _command_line().parse_arguments(
        ["template-attributes", "templates"]
    ) == TemplateAttributesArguments(templates_directory=_TEMPLATES_DIRECTORY)


def test_logic_free_prints_each_problem_and_exits_1(
    capsys: pytest.CaptureFixture[str],
) -> None:
    check_logic_free_use_case = FakeCheckLogicFreeUseCase(
        RefusedNode(template_path=PurePath("base.html"), line_number=1, node_type="Or"),
        FilteredLoop(template_path=PurePath("pages/node.html"), line_number=4),
    )
    arguments = LogicFreeArguments(templates_directory=_TEMPLATES_DIRECTORY)

    assert (
        _command_line().logic_free(arguments, check_logic_free_use_case=check_logic_free_use_case)
        == 1
    )

    assert capsys.readouterr().out == (
        "base.html:1: Or is not logic-free\n"
        "pages/node.html:4: For with an if filter is not logic-free\n"
    )
    assert check_logic_free_use_case.templates_directories == [_TEMPLATES_DIRECTORY]


def test_logic_free_on_logic_free_templates_prints_nothing_and_exits_0(
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = LogicFreeArguments(templates_directory=_TEMPLATES_DIRECTORY)

    assert (
        _command_line().logic_free(arguments, check_logic_free_use_case=FakeCheckLogicFreeUseCase())
        == 0
    )

    assert capsys.readouterr().out == ""


def test_template_attributes_prints_the_attributes_sorted_and_comma_joined_and_exits_0(
    capsys: pytest.CaptureFixture[str],
) -> None:
    list_template_attributes_use_case = FakeListTemplateAttributesUseCase("size_mib", "filename")
    arguments = TemplateAttributesArguments(templates_directory=_TEMPLATES_DIRECTORY)

    exit_code = _command_line().template_attributes(
        arguments, list_template_attributes_use_case=list_template_attributes_use_case
    )

    assert exit_code == 0
    assert capsys.readouterr().out == "filename,size_mib\n"
    assert list_template_attributes_use_case.templates_directories == [_TEMPLATES_DIRECTORY]


def test_logic_free_on_a_broken_input_prints_its_error_on_one_line_and_exits_1(
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = LogicFreeArguments(templates_directory=_TEMPLATES_DIRECTORY)
    check_logic_free_use_case = FakeCheckLogicFreeUseCase(broken_input=_BROKEN_INPUT)

    assert (
        _command_line().logic_free(arguments, check_logic_free_use_case=check_logic_free_use_case)
        == 1
    )

    assert capsys.readouterr() == ("", "error: page.html:2: Encountered unknown tag 'elif'.\n")


def test_template_attributes_on_a_broken_input_prints_its_error_on_one_line_and_exits_1(
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = TemplateAttributesArguments(templates_directory=_TEMPLATES_DIRECTORY)
    list_template_attributes_use_case = FakeListTemplateAttributesUseCase(
        broken_input=_BROKEN_INPUT
    )

    exit_code = _command_line().template_attributes(
        arguments, list_template_attributes_use_case=list_template_attributes_use_case
    )

    assert exit_code == 1
    assert capsys.readouterr() == ("", "error: page.html:2: Encountered unknown tag 'elif'.\n")


def test_an_absolute_templates_directory_is_taken_as_it_is() -> None:
    assert _command_line().parse_arguments(
        ["template-attributes", "/srv/templates"]
    ) == TemplateAttributesArguments(templates_directory=PurePath("/srv/templates"))


@pytest.mark.parametrize("command", ["logic-free", "template-attributes"])
def test_a_check_requires_the_templates_directory(
    *, command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments([command])

    assert exit_info.value.code == 2
    assert "the following arguments are required: templates_directory" in capsys.readouterr().err


def test_the_bare_invocation_is_refused_with_a_usage_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments([])

    assert exit_info.value.code == 2
    assert capsys.readouterr().err.startswith("usage: template_checks ")


def test_the_help_lists_the_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(["--help"])

    assert exit_info.value.code == 0
    assert "{logic-free,template-attributes}" in capsys.readouterr().out
