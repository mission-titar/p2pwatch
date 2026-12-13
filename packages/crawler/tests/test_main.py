"""``python -m p2pwatch``: its guard, since a test passes no process state, then its start refused
in a process of its own, its real stderr read."""

import importlib
import random
import re
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Literal, assert_never

import pytest
import yaml

from tests.support.adapters.driven.persistence_sqlite.helpers import (
    make_catalog,
    stamp_user_version,
)
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    database_connector,
)

_DEPLOY = Path(__file__).resolve().parents[3] / "deploy"
# The one line INFO logs before a database is opened, its instant aside.
_VERSION_LINE = re.compile(
    r"^\S+ \S+ INFO p2pwatch\.composition\.crawler_composition "
    rf"p2pwatch version {re.escape(version('p2pwatch'))}$"
)


def test_importing_the_module_runs_no_command(capsys: pytest.CaptureFixture[str]) -> None:
    importlib.import_module("p2pwatch.__main__")

    assert capsys.readouterr() == ("", "")


def _crawl_in_a_child(directory: Path) -> subprocess.CompletedProcess[str]:
    """``python -m p2pwatch crawl``, its databases in ``directory``, at the shipped log level."""
    config = directory / "crawler.yml"
    settings = {
        "shutdown_deadline_seconds": 10.0,
        "search": {
            "keywords": ["keroro"],
            "backoff": {
                "base_seconds": 2.0,
                "cap_seconds": 60.0,
                "factor": 2.0,
                "jitter_ratio": 0.0,
            },
        },
        "amule_api_password": "${AMULE_API_PASSWORD}",
        "catalog_db_path": str(directory / "catalog.db"),
        "local_db_path": str(directory / "local.db"),
    }
    config.write_text(yaml.safe_dump(settings), encoding="utf-8")
    argv = ["crawl", "--config", str(config), "--targets", str(_DEPLOY / "targets.yml")]
    return subprocess.run(
        [sys.executable, "-m", "p2pwatch", *argv, "--matcher", str(_DEPLOY / "matcher.yml")],
        cwd=directory,
        env={"AMULE_API_PASSWORD": "s3cr3t"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


type _Spoiler = Literal[
    "newer than the code", "random bytes", "random bytes beside a current catalog"
]


def _random_bytes(path: Path) -> None:
    path.write_bytes(random.Random(0).randbytes(4096))


def _spoil(path: Path, *, spoiler: _Spoiler) -> None:
    """Spoils the database at ``path`` as ``spoiler`` names."""
    match spoiler:
        case "newer than the code":
            stamp_user_version(path, version=999)
        case "random bytes":
            _random_bytes(path)
        case "random bytes beside a current catalog":
            make_catalog(path.parent / "catalog.db", content={})  # a new one logs its migrations
            _random_bytes(path)
        case _:  # pragma: no cover
            assert_never(spoiler)


@pytest.mark.parametrize(
    ("filename", "spoiler", "reason"),
    [
        (
            "catalog.db",
            "newer than the code",
            f"db at version 999, code at version {database_connector().catalog_version()}: "
            "db newer than the code",
        ),
        ("catalog.db", "random bytes", "file is not a database"),
        ("local.db", "random bytes beside a current catalog", "file is not a database"),
    ],
    ids=["catalog-newer-than-the-code", "catalog-of-random-bytes", "local-of-random-bytes"],
)
def test_a_database_the_start_cannot_open_refuses_it_in_one_line_naming_the_file(
    *, tmp_path: Path, filename: str, spoiler: _Spoiler, reason: str
) -> None:
    _spoil(tmp_path / filename, spoiler=spoiler)

    child = _crawl_in_a_child(tmp_path)

    assert child.returncode == 1
    assert [_VERSION_LINE.sub("<version line>", line) for line in child.stderr.splitlines()] == [
        "<version line>",
        f"Database refused, refusing to start: {reason} ({tmp_path / filename})",
    ]
