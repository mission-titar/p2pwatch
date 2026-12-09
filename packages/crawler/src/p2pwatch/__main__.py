"""``python -m p2pwatch``: reads the process state and runs ``main`` on it."""

import logging
import os
import sys
from pathlib import Path

from p2pwatch.composition.main import WEBUI_PORT, main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(
        main(
            sys.argv[1:],
            env=os.environ,
            cwd=Path.cwd(),
            root_logger=logging.getLogger(),
            webui_port=WEBUI_PORT,
        )
    )
