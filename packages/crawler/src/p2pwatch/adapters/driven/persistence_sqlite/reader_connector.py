"""What opens a read-only connection to a database: ``SqliteDatabaseConnector.open_reader``."""

import sqlite3
from pathlib import Path
from typing import Protocol


class ReaderConnector(Protocol):
    def __call__(self, path: Path, /) -> sqlite3.Connection: ...
