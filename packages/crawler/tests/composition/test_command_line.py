"""The command line, wired to the real adapters and composition."""

import logging
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from p2pwatch.composition.command_line import WEBUI_PORT, build_command_line
from tests.fakes.fake_health_endpoint_server import FakeHealthEndpointServer
from tests.support.adapters.driven.config import shipped_4_1_0
from tests.support.adapters.driven.persistence_sqlite.helpers import (
    HASH_A,
    HASH_B,
    count,
    make_catalog,
)
from tests.support.adapters.driven.persistence_sqlite.older_catalog import open_catalog_at
from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import open_catalog
from tests.support.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    pre_migration_copies,
)

_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
_DEPLOY = _REPOSITORY_ROOT / "deploy"
_ENV = {"AMULE_API_PASSWORD": "s3cr3t"}
# Never 8080: a node up on the same host publishes it on every interface.
_UNUSED_WEBUI_PORT = 9


def _run(argv: list[str], *, cwd: Path) -> int:
    command_line = build_command_line(
        env=_ENV, cwd=cwd, root_logger=logging.getLogger(), webui_port=_UNUSED_WEBUI_PORT
    )
    return command_line.run(argv)


def _paths_argv(*, config: Path, matcher: Path = _DEPLOY / "matcher.yml") -> list[str]:
    targets = _DEPLOY / "targets.yml"
    return ["--config", str(config), "--targets", str(targets), "--matcher", str(matcher)]


def test_crawl_refuses_to_start_with_a_wrong_crawler_config_beside_a_wrong_matcher(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "crawler.yml"
    broken.write_text("catalog_db_path: c\nlocal_db_path: l\n", encoding="utf-8")
    broken_matcher = tmp_path / "matcher.yml"
    broken_matcher.write_text("tokens: {}\nrules: {}\n", encoding="utf-8")

    argv = ["crawl", *_paths_argv(config=broken, matcher=broken_matcher)]
    assert _run(argv, cwd=tmp_path) == 1

    *crawler_lines, matcher_line = capsys.readouterr().err.splitlines()
    assert len(crawler_lines) == 3  # two root keys and the search keywords missing
    assert all(
        line.startswith(f"Invalid config, refusing to start: {broken}: ") for line in crawler_lines
    )
    assert matcher_line.startswith(f"Invalid config, refusing to start: {broken_matcher}: ")


@pytest.mark.parametrize(
    ("command", "refusal"),
    [("validate-config", "Invalid config"), ("crawl", "Invalid config, refusing to start")],
)
def test_the_files_4_1_0_shipped_give_exactly_their_14_problems_one_line_each(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str, refusal: str
) -> None:
    argv = [
        command,
        "--config",
        str(shipped_4_1_0.CRAWLER_PATH),
        "--targets",
        str(shipped_4_1_0.TARGETS_PATH),
        "--matcher",
        str(shipped_4_1_0.MATCHER_PATH),
    ]
    command_line = build_command_line(
        env=shipped_4_1_0.ENV,
        cwd=tmp_path,
        root_logger=logging.getLogger(),
        webui_port=_UNUSED_WEBUI_PORT,
    )

    assert command_line.run(argv) == 1

    assert capsys.readouterr().err.splitlines() == [
        f"{refusal}: {path}: {key}: {message}" for path, key, message in shipped_4_1_0.PROBLEMS
    ]


def test_validate_config_from_the_repository_root_accepts_the_shipped_config(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _run(["validate-config"], cwd=_REPOSITORY_ROOT) == 0

    assert capsys.readouterr().out == "Config valid\n"


def test_validate_config_refuses_a_broken_matcher(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken_matcher = tmp_path / "matcher.yml"
    broken_matcher.write_text("tokens: {}\nrules: {}\n", encoding="utf-8")

    argv = ["validate-config", *_paths_argv(config=_DEPLOY / "crawler.yml", matcher=broken_matcher)]
    assert _run(argv, cwd=tmp_path) == 1

    assert capsys.readouterr().err.startswith("Invalid config: ")


def test_validate_config_lists_an_absent_targets_beside_a_wrong_matcher(
    *, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    targets = tmp_path / "targets.yml"
    matcher = tmp_path / "matcher.yml"
    matcher.write_text("rules: {}\n", encoding="utf-8")
    argv = ["--config", str(_DEPLOY / "crawler.yml"), "--targets", str(targets)]

    assert _run(["validate-config", *argv, "--matcher", str(matcher)], cwd=tmp_path) == 1

    [targets_line, matcher_line] = capsys.readouterr().err.splitlines()
    assert targets_line == f"Invalid config: {targets}: No such file or directory"
    assert matcher_line == f"Invalid config: {matcher}: rules: Input should be a valid list"


def test_health_asks_the_webui_s_health_on_the_port_given(tmp_path: Path) -> None:
    with FakeHealthEndpointServer() as webui:
        command_line = build_command_line(
            env=_ENV, cwd=tmp_path, root_logger=logging.getLogger(), webui_port=webui.port
        )

        assert command_line.run(["health"]) == 0

    assert webui.request_lines == ["GET /health HTTP/1.1"]


def test_the_webui_is_served_on_the_port_compose_publishes() -> None:
    compose = yaml.safe_load((_DEPLOY / "compose.yml").read_text(encoding="utf-8"))
    [published] = compose["services"]["p2pwatch"]["ports"]
    assert int(published.rpartition(":")[2]) == WEBUI_PORT


def test_merge_of_two_catalogs_named_under_cwd_into_a_new_one_holds_both(
    *, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for letter, ed2k in (("a", HASH_A), ("b", HASH_B)):
        make_catalog(
            tmp_path / f"{letter}.db", content={"files": [{"native_id": ed2k, "size_bytes": 100}]}
        )
    merged = tmp_path / "merged.db"

    with caplog.at_level(logging.INFO):
        # Relative names, under a ``cwd`` that is not the process's own.
        assert _run(["merge", "--output", "merged.db", "a.db", "b.db"], cwd=tmp_path) == 0

    assert count(merged, table="files") == 2
    done = next(record for record in caplog.records if record.getMessage().startswith("merge done"))
    # An operator's filters keep its module's name.
    assert done.name == "p2pwatch.application.use_cases.merge_catalogs"


_MERGES_INTO_A = [
    ["merge", "--into", "a.db", "a.db", "b.db"],
    ["merge", "--output", "a.db", "--force", "b.db"],
]


@pytest.mark.parametrize("argv", _MERGES_INTO_A)
def test_merge_refuses_a_destination_another_connection_holds_in_one_line(
    *, tmp_path: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    destination = make_catalog(tmp_path / "a.db", content={})
    make_catalog(tmp_path / "b.db", content={"files": [{"native_id": HASH_B, "size_bytes": 100}]})

    with closing(open_catalog(destination)):
        assert _run(argv, cwd=tmp_path) == 2

    assert capsys.readouterr().err == (
        f"Merge failed: destination {destination} is held by another process: stop the node first\n"
    )
    assert count(destination, table="files") == 0


@pytest.mark.parametrize("argv", _MERGES_INTO_A)
def test_merge_copies_a_version_5_destination(*, tmp_path: Path, argv: list[str]) -> None:
    open_catalog_at(tmp_path / "a.db", version=5).close()
    make_catalog(tmp_path / "b.db", content={"files": [{"native_id": HASH_B, "size_bytes": 100}]})
    before = datetime.now(UTC).replace(microsecond=0)  # noqa: TID251

    assert _run(argv, cwd=tmp_path) == 0

    after = datetime.now(UTC)  # noqa: TID251
    [(prefix, instant)] = pre_migration_copies(tmp_path)
    assert prefix == "a.db.pre-0006"
    assert before <= instant <= after
