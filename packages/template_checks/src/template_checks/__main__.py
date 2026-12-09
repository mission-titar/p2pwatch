"""``python -m template_checks``: reads the process state and runs ``main`` on it."""

import sys
from pathlib import Path

from template_checks.composition.main import main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:], cwd=Path.cwd()))
