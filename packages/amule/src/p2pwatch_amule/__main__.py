"""``python -m p2pwatch_amule``: reads the process state and runs ``main`` on it."""

import logging
import os
import sys

from p2pwatch_amule.composition.main import AMULE_API_URL, main

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(
        main(
            sys.argv[1:],
            env=os.environ,
            root_logger=logging.getLogger(),
            amule_api_url=AMULE_API_URL,
        )
    )
