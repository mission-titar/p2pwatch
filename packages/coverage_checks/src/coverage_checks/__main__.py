"""``python -m coverage_checks``: reads the process state and runs ``main`` on it."""

import sys
import tempfile
from pathlib import Path

from coverage_checks.composition.main import main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(
        main(sys.argv[1:], cwd=Path.cwd(), temporary_directory=Path(tempfile.gettempdir()))
    )
