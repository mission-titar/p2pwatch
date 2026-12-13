"""``FilesystemConfigChecker``: reads each file as the crawl does, ``crawler.yml`` from its env."""

from pathlib import Path, PurePath
from typing import Literal, assert_never, get_args

import pytest

from p2pwatch.adapters.driven.config.filesystem_config_checker import FilesystemConfigChecker
from p2pwatch.domain.config_problem import ConfigProblem

_DEPLOY = Path(__file__).resolve().parents[6] / "deploy"
_ENV = {"AMULE_API_PASSWORD": "s3cr3t"}


type _FileKind = Literal["crawler", "targets", "matcher"]


def _check(path: PurePath, *, kind: _FileKind) -> tuple[ConfigProblem, ...]:
    """The problems of the file of ``kind`` at ``path``, the password in the env."""
    config_checker = FilesystemConfigChecker(_ENV)
    match kind:
        case "crawler":
            return config_checker.check_crawler_config(path)
        case "targets":
            return config_checker.check_targets(path)
        case "matcher":
            return config_checker.check_matcher_config(path)
        case _:  # pragma: no cover
            assert_never(kind)


def test_the_shipped_files_have_no_problem_with_the_password_in_the_env() -> None:
    config_checker = FilesystemConfigChecker(_ENV)

    assert config_checker.check_crawler_config(PurePath(_DEPLOY / "crawler.yml")) == ()
    assert config_checker.check_targets(PurePath(_DEPLOY / "targets.yml")) == ()
    assert config_checker.check_matcher_config(PurePath(_DEPLOY / "matcher.yml")) == ()


def test_a_variable_missing_from_the_env_given_is_a_problem_naming_its_key() -> None:
    path = PurePath(_DEPLOY / "crawler.yml")

    [problem] = FilesystemConfigChecker({}).check_crawler_config(path)

    assert (problem.file_path, problem.key) == (path, "amule_api_password")


@pytest.mark.parametrize(
    ("kind", "text", "key", "message"),
    [
        ("targets", "episodes: nope\n", "episodes", "Input should be a valid list"),
        ("matcher", "rules: {}\n", "rules", "Input should be a valid list"),
    ],
    ids=["targets", "matcher"],
)
def test_a_wrong_policy_file_is_a_problem_of_it(
    *,
    tmp_path: Path,
    kind: _FileKind,
    text: str,
    key: str | None,
    message: str,
) -> None:
    path = tmp_path / "policy.yml"
    path.write_text(text, encoding="utf-8")

    [problem] = _check(PurePath(path), kind=kind)

    assert (problem.file_path, problem.key) == (path, key)
    assert problem.message.startswith(message)


@pytest.mark.parametrize("kind", get_args(_FileKind.__value__))
def test_an_absent_file_is_one_problem_of_it_naming_no_key(
    *, tmp_path: Path, kind: _FileKind
) -> None:
    path = PurePath(tmp_path / "absent.yml")

    assert _check(path, kind=kind) == (
        ConfigProblem(file_path=path, key=None, message="No such file or directory"),
    )


@pytest.mark.parametrize(
    "text",
    ["episodes: [1, 2\n", "episodes: " + "[" * 1000 + "]" * 1000 + "\n", "episodes: []\x01\n"],
    ids=["unclosed", "nested past the recursion limit", "control character"],
)
def test_a_file_that_is_not_yaml_is_one_problem_of_it(*, tmp_path: Path, text: str) -> None:
    path = tmp_path / "targets.yml"
    path.write_text(text, encoding="utf-8")

    [problem] = FilesystemConfigChecker(_ENV).check_targets(PurePath(path))

    assert (problem.file_path, problem.key) == (path, None)
    assert problem.message.startswith("invalid YAML: ")


@pytest.mark.parametrize(
    ("kind", "text", "problems"),
    [
        (
            "crawler",
            (_DEPLOY / "crawler.yml").read_text(encoding="utf-8")
            + "shutdown_deadline_seconds: 10.0\n",
            [("shutdown_deadline_seconds", "written twice, at lines 4 and 54")],
        ),
        (
            "targets",
            "episodes: []\nepisodes: nope\n",
            [
                ("episodes", "written twice, at lines 1 and 2"),
                ("episodes", "Input should be a valid list"),
            ],
        ),
        (
            "matcher",
            "rules: []\nrules: {}\n",
            [
                ("rules", "written twice, at lines 1 and 2"),
                ("rules", "Input should be a valid list"),
            ],
        ),
    ],
    ids=["crawler", "targets", "matcher"],
)
def test_a_key_written_twice_is_listed_before_the_problems_of_its_latest_value(
    *, tmp_path: Path, kind: _FileKind, text: str, problems: list[tuple[str, str]]
) -> None:
    path = tmp_path / "twice.yml"
    path.write_text(text, encoding="utf-8")

    found = _check(PurePath(path), kind=kind)

    assert [(problem.file_path, problem.key, problem.message) for problem in found] == [
        (path, key, message) for key, message in problems
    ]
