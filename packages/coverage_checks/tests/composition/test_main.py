"""``main``: the subcommand ``argv`` names, run on the real check in the given cwd and temporary
directory."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Protocol

import pytest
from coverage import Coverage

from coverage_checks.composition.main import main

SIZES = """\
def is_short(size):
    if size < 10:
        return True
    return False
"""


class MeasuredModuleCall(Protocol):
    def __call__(self, module: ModuleType, /) -> object: ...


def _measure_sizes(
    package_directory: Path, *, calls_by_context: dict[str, MeasuredModuleCall]
) -> None:
    """Writes `src/pkg/sizes.py` and records its run as pytest-cov's per-test contexts do."""
    module = package_directory / "src" / "pkg" / "sizes.py"
    module.parent.mkdir(parents=True)
    module.write_text(SIZES)
    (package_directory / "pyproject.toml").write_text('[project]\nname = "pkg"\n')
    coverage = Coverage(
        data_file=str(package_directory / ".coverage"),
        branch=True,
        config_file=False,
        source=[str(package_directory / "src")],
    )
    coverage.start()
    try:
        spec = importlib.util.spec_from_file_location("sizes", module)
        assert spec is not None and spec.loader is not None
        sizes = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sizes)
        for context, call in calls_by_context.items():
            coverage.switch_context(context)
            call(sizes)
    finally:
        coverage.stop()
    coverage.save()


def test_unit_coverage_checks_the_package_in_the_cwd_and_names_it_in_the_summary(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cwd, temporary_directory = tmp_path / "pkg", tmp_path / "tmp"
    (cwd / "tests").mkdir(parents=True)
    (cwd / "tests" / "test_sizes.py").write_text("")
    _measure_sizes(
        cwd,
        calls_by_context={
            "tests/test_sizes.py::test_short|run": lambda sizes: sizes.is_short(3),
            "tests/test_sizes.py::test_long|run": lambda sizes: sizes.is_short(30),
        },
    )
    temporary_directory.mkdir()

    exit_code = main(["unit-coverage"], cwd=cwd, temporary_directory=temporary_directory)

    assert exit_code == 0

    assert capsys.readouterr().out == (
        "pkg: 1 test files map to 1 of 1 modules, 0 are listed without a unit;"
        " 0 of 1 modules short of their own tests\n"
    )
    assert list(temporary_directory.iterdir()) == []  # coverage.py's report gone with its directory


def test_unit_coverage_without_recorded_coverage_ends_in_one_error_line_naming_the_data_file(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "sizes.py").write_text(SIZES)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "pkg"\n')

    exit_code = main(["unit-coverage"], cwd=tmp_path, temporary_directory=tmp_path)

    assert exit_code == 1

    assert capsys.readouterr() == (
        "",
        f"error: {tmp_path / '.coverage'}: no per-test branch coverage; run this package's"
        " pytest first, with branch coverage and --cov-context=test\n",
    )


def test_unit_coverage_outside_a_package_ends_in_one_error_line_naming_its_pyproject(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["unit-coverage"], cwd=tmp_path, temporary_directory=tmp_path)

    assert exit_code == 1

    assert capsys.readouterr() == (
        "",
        f"error: {tmp_path / 'pyproject.toml'}: No such file or directory\n",
    )


def test_unit_coverage_leaves_the_temporary_directory_as_it_found_it_even_on_a_broken_input(
    tmp_path: Path,
) -> None:
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "sizes.py").write_text("LIMIT = 10\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "pkg"\n')
    temporary_directory = tmp_path / "tmp"
    temporary_directory.mkdir()

    exit_code = main(["unit-coverage"], cwd=tmp_path, temporary_directory=temporary_directory)

    assert exit_code == 1  # no coverage recorded
    assert list(temporary_directory.iterdir()) == []


def test_unit_coverage_makes_its_report_directory_in_the_temporary_directory(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "pkg"\n')

    with pytest.raises(FileNotFoundError) as raised:
        main(["unit-coverage"], cwd=tmp_path, temporary_directory=tmp_path / "absent")

    assert Path(raised.value.filename).parent == tmp_path / "absent"
