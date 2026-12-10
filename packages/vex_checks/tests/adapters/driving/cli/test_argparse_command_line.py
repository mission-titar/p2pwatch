"""The command line: one subcommand per check, parsed into its paths, its problems printed."""

from collections.abc import Sequence
from pathlib import PurePath
from typing import Protocol

import pytest

from tests.fakes.application.services.fake_check_applied_claims_use_case import (
    AppliedClaimsCheck,
    FakeCheckAppliedClaimsUseCase,
)
from tests.fakes.application.services.fake_check_claim_coverage_use_case import (
    FakeCheckClaimCoverageUseCase,
)
from tests.fakes.application.services.fake_check_image_claims_use_case import (
    FakeCheckImageClaimsUseCase,
    ImageClaimsCheck,
)
from vex_checks.adapters.driving.cli.argparse_command_line import (
    AppliedClaimsArguments,
    ArgparseCommandLine,
    ClaimCoverageArguments,
    ImageClaimsArguments,
)
from vex_checks.domain.broken_input_error import BrokenInputError
from vex_checks.domain.claim_problem import ClaimProblem

_CWD = PurePath("/work/repo")
_SBOM_PATH = _CWD / "s.json"
_VEX_PATH = _CWD / "v.json"
_IMAGE_COMMANDS = ["image-claims", "applied-claims"]
_SARIF_OPTIONS = pytest.mark.parametrize(
    ("options", "sarif_path"),
    [([], None), (["--sarif", "o.sarif"], _CWD / "o.sarif")],
    ids=["printed-by-default", "sarif-to-its-path"],
)
_PROBLEMS = (
    ClaimProblem(advisory_id="CVE-A", message="dpkg package 'nghttp2' is present"),
    ClaimProblem(advisory_id="CVE-B", message="declared amule 2.1.1 is below 2.1.2"),
)
_VEX_LOCATION = "security/crawler.vex.openvex.json"
_BROKEN_INPUT = BrokenInputError("/work/repo/security/crawler.vex.json: no such file")


def _command_line() -> ArgparseCommandLine:
    return ArgparseCommandLine(cwd=_CWD)


class _ImageCheck(Protocol):
    def __call__(
        self,
        *,
        problems: Sequence[ClaimProblem] = (),
        sarif_path: PurePath | None = None,
        broken_input_error: BrokenInputError | None = None,
    ) -> int: ...


def _image_claims(
    *,
    problems: Sequence[ClaimProblem] = (),
    sarif_path: PurePath | None = None,
    broken_input_error: BrokenInputError | None = None,
) -> int:
    """``image-claims``' exit code on a use case answering ``problems`` or raising."""
    check_image_claims_use_case = FakeCheckImageClaimsUseCase(
        problems, vex_location=_VEX_LOCATION, broken_input_error=broken_input_error
    )
    arguments = ImageClaimsArguments(
        sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=sarif_path
    )
    return _command_line().image_claims(
        arguments, check_image_claims_use_case=check_image_claims_use_case
    )


def _applied_claims(
    *,
    problems: Sequence[ClaimProblem] = (),
    sarif_path: PurePath | None = None,
    broken_input_error: BrokenInputError | None = None,
) -> int:
    """``applied-claims``' exit code on a use case answering ``problems`` or raising."""
    check_applied_claims_use_case = FakeCheckAppliedClaimsUseCase(
        problems, vex_location=_VEX_LOCATION, broken_input_error=broken_input_error
    )
    arguments = AppliedClaimsArguments(
        sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=sarif_path
    )
    return _command_line().applied_claims(
        arguments, check_applied_claims_use_case=check_applied_claims_use_case
    )


_IMAGE_CHECKS = pytest.mark.parametrize(
    "image_check", [_image_claims, _applied_claims], ids=_IMAGE_COMMANDS
)


@_SARIF_OPTIONS
def test_image_claims_takes_the_sbom_the_vex_and_its_sarif_output_under_the_cwd(
    *, options: list[str], sarif_path: PurePath | None
) -> None:
    argv = ["image-claims", "--sbom", "s.json", "--vex", "v.json", *options]

    assert _command_line().parse_arguments(argv) == ImageClaimsArguments(
        sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=sarif_path
    )


@_SARIF_OPTIONS
def test_applied_claims_takes_the_sbom_the_vex_and_its_sarif_output_under_the_cwd(
    *, options: list[str], sarif_path: PurePath | None
) -> None:
    argv = ["applied-claims", "--sbom", "s.json", "--vex", "v.json", *options]

    assert _command_line().parse_arguments(argv) == AppliedClaimsArguments(
        sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=sarif_path
    )


@pytest.mark.parametrize(
    ("vex", "vex_path"),
    [
        ("../security/v.json", PurePath("/work/repo/../security/v.json")),
        ("/tmp/v.json", PurePath("/tmp/v.json")),
    ],
    ids=["relative-under-the-cwd-unresolved", "absolute-as-given"],
)
def test_an_image_check_takes_the_vex_under_the_cwd_as_written(
    *, vex: str, vex_path: PurePath
) -> None:
    sbom_path = PurePath("/s.json")

    assert _command_line().parse_arguments(
        ["image-claims", "--sbom", "/s.json", "--vex", vex]
    ) == ImageClaimsArguments(sbom_path=sbom_path, vex_path=vex_path, sarif_path=None)
    assert _command_line().parse_arguments(
        ["applied-claims", "--sbom", "/s.json", "--vex", vex]
    ) == AppliedClaimsArguments(sbom_path=sbom_path, vex_path=vex_path, sarif_path=None)


def test_claim_coverage_is_parsed() -> None:
    assert _command_line().parse_arguments(["claim-coverage"]) == ClaimCoverageArguments()


def test_image_claims_hands_the_use_case_its_paths() -> None:
    check_image_claims_use_case = FakeCheckImageClaimsUseCase()
    arguments = ImageClaimsArguments(
        sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=_CWD / "o.sarif"
    )

    _command_line().image_claims(arguments, check_image_claims_use_case=check_image_claims_use_case)

    assert check_image_claims_use_case.checks == [
        ImageClaimsCheck(sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=_CWD / "o.sarif")
    ]


def test_applied_claims_hands_the_use_case_its_paths() -> None:
    check_applied_claims_use_case = FakeCheckAppliedClaimsUseCase()
    arguments = AppliedClaimsArguments(
        sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=_CWD / "o.sarif"
    )

    _command_line().applied_claims(
        arguments, check_applied_claims_use_case=check_applied_claims_use_case
    )

    assert check_applied_claims_use_case.checks == [
        AppliedClaimsCheck(sbom_path=_SBOM_PATH, vex_path=_VEX_PATH, sarif_path=_CWD / "o.sarif")
    ]


@_IMAGE_CHECKS
def test_an_image_check_prints_each_problem_as_an_error_and_returns_one(
    *, image_check: _ImageCheck, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_check(problems=_PROBLEMS) == 1

    assert capsys.readouterr().out == (
        "::error::CVE-A: dpkg package 'nghttp2' is present (security/crawler.vex.openvex.json)\n"
        "::error::CVE-B: declared amule 2.1.1 is below 2.1.2 (security/crawler.vex.openvex.json)\n"
    )


@_IMAGE_CHECKS
def test_an_image_check_with_no_problem_prints_nothing_and_returns_zero(
    *, image_check: _ImageCheck, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_check() == 0

    assert capsys.readouterr().out == ""


@_IMAGE_CHECKS
def test_an_image_check_asked_for_sarif_prints_nothing_and_returns_zero_despite_problems(
    *, image_check: _ImageCheck, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_check(problems=_PROBLEMS, sarif_path=_CWD / "o") == 0

    assert capsys.readouterr().out == ""


@_IMAGE_CHECKS
def test_an_image_check_on_a_broken_input_prints_one_error_line_and_returns_one(
    *, image_check: _ImageCheck, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_check(broken_input_error=_BROKEN_INPUT) == 1

    assert capsys.readouterr() == (
        "",
        "error: /work/repo/security/crawler.vex.json: no such file\n",
    )


@pytest.mark.parametrize("command", _IMAGE_COMMANDS)
@pytest.mark.parametrize("option", ["--format", "--output"])
def test_an_image_check_refuses_the_former_format_and_output_options(
    *, command: str, option: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(
            [command, "--sbom", "s.json", "--vex", "v.json", option, "o"]
        )

    assert exit_info.value.code == 2
    assert f"unrecognized arguments: {option} o" in capsys.readouterr().err


@pytest.mark.parametrize("command", _IMAGE_COMMANDS)
def test_an_image_check_requires_the_sbom_and_the_vex(
    *, command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments([command])

    assert exit_info.value.code == 2
    assert "the following arguments are required: --sbom, --vex" in capsys.readouterr().err


def test_claim_coverage_prints_each_problem_as_an_error_and_returns_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    check_claim_coverage_use_case = FakeCheckClaimCoverageUseCase(
        [
            ClaimProblem(advisory_id="CVE-A", message="claim has no premise or code rule"),
            ClaimProblem(advisory_id="CVE-B", message="premise has no claim"),
        ]
    )

    assert _command_line().claim_coverage(check_claim_coverage_use_case) == 1

    assert capsys.readouterr().out == (
        "::error::CVE-A: claim has no premise or code rule\n::error::CVE-B: premise has no claim\n"
    )
    assert check_claim_coverage_use_case.check_count == 1


def test_claim_coverage_with_no_problem_prints_nothing_and_returns_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    check_claim_coverage_use_case = FakeCheckClaimCoverageUseCase()

    assert _command_line().claim_coverage(check_claim_coverage_use_case) == 0

    assert capsys.readouterr().out == ""
    assert check_claim_coverage_use_case.check_count == 1


def test_a_broken_input_is_printed_as_one_error_line_and_returns_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    check_claim_coverage_use_case = FakeCheckClaimCoverageUseCase(broken_input_error=_BROKEN_INPUT)

    assert _command_line().claim_coverage(check_claim_coverage_use_case) == 1

    captured = capsys.readouterr()
    assert captured.err == "error: /work/repo/security/crawler.vex.json: no such file\n"
    assert captured.out == ""


@pytest.mark.parametrize("command", ["source-claims", "stale-claims"])
def test_a_former_check_is_no_subcommand(
    *, command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments([command])

    assert exit_info.value.code == 2
    assert f"invalid choice: '{command}'" in capsys.readouterr().err


def test_the_bare_invocation_is_refused_with_a_usage_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments([])

    assert exit_info.value.code == 2
    assert capsys.readouterr().err.startswith("usage: vex_checks ")


def test_the_help_lists_the_subcommands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _command_line().parse_arguments(["--help"])

    assert exit_info.value.code == 0
    assert "{image-claims,applied-claims,claim-coverage}" in capsys.readouterr().out
