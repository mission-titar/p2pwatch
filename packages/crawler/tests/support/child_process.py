"""A scenario run in a Python of its own, for a test whose subject exits the process."""

import subprocess
import sys
from pathlib import Path
from typing import Protocol

_PACKAGE_DIRECTORY = Path(__file__).resolve().parents[2]


class Scenario(Protocol):
    __module__: str
    __name__: str

    def __call__(self) -> None: ...


def run_in_a_child(scenario: Scenario) -> subprocess.CompletedProcess[str]:
    """Runs ``scenario``, a function of a test module, in a child, its exit code and its stderr
    kept."""
    return subprocess.run(
        [
            sys.executable,
            "-c",
            f"from {scenario.__module__} import {scenario.__name__}; {scenario.__name__}()",
        ],
        cwd=_PACKAGE_DIRECTORY,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
