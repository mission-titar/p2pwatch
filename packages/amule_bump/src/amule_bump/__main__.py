"""``python -m amule_bump``: reads the process state and runs ``main`` on it."""

import os
import sys
import tempfile
from pathlib import Path

from amule_bump.composition.main import main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(
        main(
            sys.argv[1:],
            env=os.environ,
            cwd=Path.cwd(),
            temporary_directory=Path(tempfile.gettempdir()),
        )
    )
