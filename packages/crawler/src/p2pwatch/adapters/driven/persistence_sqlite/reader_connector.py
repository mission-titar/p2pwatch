"""Gives a read-only connection's scope on a database: ``SqliteDatabaseConnector.reader``."""

import sqlite3
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol


class ReaderConnector(Protocol):
    def __call__(self, path: Path, /) -> AbstractContextManager[sqlite3.Connection]: ...
