"""Pytest fixtures: a migrated catalog.db and local.db, and databases that cannot be read."""

from pathlib import Path

import pytest

from tests.support.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    catalog_scope,
    local_scope,
)

_NOT_A_DATABASE = b"not a database\n" * 256


@pytest.fixture
def catalog_db(tmp_path: Path) -> Path:
    """An empty catalog.db migrated by the crawler's own migrations."""
    path = tmp_path / "catalog.db"
    with catalog_scope(path):
        pass
    return path


@pytest.fixture
def local_db(tmp_path: Path) -> Path:
    """An empty local.db migrated by the crawler's own migrations."""
    path = tmp_path / "local.db"
    with local_scope(path):
        pass
    return path


@pytest.fixture(params=["missing", "not a database"])
def unreadable_database(*, request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    """A database's path where no file is, or a file whose bytes are no database's."""
    path = tmp_path / "unreadable.db"
    if request.param == "not a database":
        path.write_bytes(_NOT_A_DATABASE)
    return path


@pytest.fixture
def not_a_database(tmp_path: Path) -> Path:
    """A file whose bytes are no database's: it opens, and its first read fails."""
    path = tmp_path / "not-a-database.db"
    path.write_bytes(_NOT_A_DATABASE)
    return path
