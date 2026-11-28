"""Local 0018 drops ``reevaluation_state``, since every start reevaluates the catalog."""

from contextlib import closing
from pathlib import Path

from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.adapters.driven.persistence_sqlite.older_catalog import open_local_at


def test_0018_drops_the_reevaluation_state_and_its_fingerprint(tmp_path: Path) -> None:
    path = tmp_path / "local.db"
    with closing(open_local_at(path, version=17)) as connection:
        connection.execute(
            "INSERT INTO reevaluation_state (id, policy_fingerprint) VALUES (1, 'sha256:abc')"
        )

    with closing(open_local_at(path, version=18)) as connection:
        assert rows(connection, sql="PRAGMA user_version") == [{"user_version": 18}]
        assert (
            rows(connection, sql="SELECT name FROM sqlite_master WHERE name = 'reevaluation_state'")
            == []
        )
