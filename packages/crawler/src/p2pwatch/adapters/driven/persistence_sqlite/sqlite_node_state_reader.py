"""Read-only reads of local.db (webui spec W-D8 §node_state).

``SqliteNodeStateReader`` exposes one read:

- ``read_node_state()``: full node state: downloads, backoff, node identity.

All SQL lives in module constants, parameterized (no value interpolation).
"""

import sqlite3

from p2pwatch.adapters.driven.persistence_sqlite.backoff_read import backoff_from_row
from p2pwatch.adapters.driven.persistence_sqlite.errors import (
    wrap_sqlite_errors,
    wrap_stored_value_errors,
)
from p2pwatch.adapters.driven.persistence_sqlite.micros import micros_to_instant
from p2pwatch.adapters.driven.persistence_sqlite.tracked_download_read import (
    tracked_download_from_row,
)
from p2pwatch.application.ports.driven.node_state_reader import NodeStateReader
from p2pwatch.domain.identifiers import NodeId
from p2pwatch.domain.node_state import NodeState

# ---------------------------------------------------------------------------
# SQL constants
# ---------------------------------------------------------------------------

_SQL_DOWNLOADS = """\
SELECT
    network,
    native_id,
    target_id,
    state,
    queued_at_micros,
    completed_at_micros,
    bytes_done,
    latest_progress_at_micros,
    waiting_reason,
    failure_reason
FROM downloads
ORDER BY queued_at_micros ASC, native_id ASC
"""

_SQL_BACKOFF = """\
SELECT client_name, channel, attempts, started_at_micros, delay_seconds
FROM backoff_states
ORDER BY client_name ASC, channel ASC
"""

_SQL_NODE_IDENTITY = """\
SELECT node_id, created_at_micros FROM node_identity
"""


# ---------------------------------------------------------------------------
# SqliteNodeStateReader
# ---------------------------------------------------------------------------


class SqliteNodeStateReader(NodeStateReader):
    """Reads local.db on a read-only connection, which only the thread that opened it uses."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    @wrap_sqlite_errors()
    def read_node_state(self) -> NodeState:
        connection = self._connection
        downloads = tuple(map(tracked_download_from_row, connection.execute(_SQL_DOWNLOADS)))
        backoff_state_by_key = dict(map(backoff_from_row, connection.execute(_SQL_BACKOFF)))
        identity_row = connection.execute(_SQL_NODE_IDENTITY).fetchone()
        if identity_row is None:
            node_id, created_at = None, None
        else:
            node_id = NodeId(identity_row["node_id"])
            with wrap_stored_value_errors():
                created_at = micros_to_instant(identity_row["created_at_micros"])
        return NodeState(
            node_id=node_id,
            created_at=created_at,
            downloads=downloads,
            backoff_state_by_key=backoff_state_by_key,
        )
