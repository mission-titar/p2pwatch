# Repaired for main-runs-the-chosen-subcommand, block 10: the connector's _open patched, main called.
"""The crawler as the image runs it, with malloc_trim(0) after each database open: the candidate fix.

python crawl_with_trim.py <the crawl command line's arguments>
"""

import ctypes
import logging
import os
import sys
from pathlib import Path

from p2pwatch.adapters.driven.persistence_sqlite import sqlite_database_connector
from p2pwatch.composition.main import WEBUI_PORT, main

_trim = ctypes.CDLL("libc.so.6").malloc_trim
_open = sqlite_database_connector.SqliteDatabaseConnector._open


def open_then_trim(self, path, *, scripts, exclusive):
    connection = _open(self, path, scripts=scripts, exclusive=exclusive)
    _trim(0)
    return connection


sqlite_database_connector.SqliteDatabaseConnector._open = open_then_trim
raise SystemExit(
    main(
        sys.argv[1:],
        env=os.environ,
        cwd=Path.cwd(),
        root_logger=logging.getLogger(),
        webui_port=WEBUI_PORT,
    )
)
