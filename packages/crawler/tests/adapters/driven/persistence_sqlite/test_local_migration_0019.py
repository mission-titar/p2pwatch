"""Local 0019 drops ``pending_notifications``, since the outbox lives in memory only."""

from contextlib import closing
from pathlib import Path

from tests.support.adapters.driven.persistence_sqlite.named_row import rows
from tests.support.adapters.driven.persistence_sqlite.older_catalog import open_local_at


def test_0019_drops_the_pending_notifications_and_their_rows(tmp_path: Path) -> None:
    path = tmp_path / "local.db"
    with closing(open_local_at(path, version=18)) as connection:
        connection.execute(
            "INSERT INTO pending_notifications VALUES"
            " (1, 'discord', 'operations', 1, 'completed_download', '{}')"
        )

    with closing(open_local_at(path, version=19)) as connection:
        assert rows(connection, sql="PRAGMA user_version") == [{"user_version": 19}]
        assert (
            rows(
                connection,
                sql="SELECT name FROM sqlite_master WHERE name = 'pending_notifications'",
            )
            == []
        )
