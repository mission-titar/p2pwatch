"""``python -m vex_checks``: reads the process state and runs ``main`` on it."""

import os
import sys
from pathlib import Path

from vex_checks.composition.main import main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:], env=os.environ, cwd=Path.cwd()))
