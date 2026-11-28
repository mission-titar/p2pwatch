"""Docker's healthcheck outlasts the health command's own bound on its answer."""

import re
from pathlib import Path

import yaml

from p2pwatch.composition.command_line import HEALTH_TIMEOUT_SECONDS

_DEPLOY = Path(__file__).resolve().parents[4] / "deploy"
_SECONDS = re.compile(r"(\d+)s")


def test_compose_cuts_the_health_command_only_past_its_own_bound() -> None:
    compose = yaml.safe_load((_DEPLOY / "compose.yml").read_text(encoding="utf-8"))
    timeout = _SECONDS.fullmatch(compose["services"]["p2pwatch"]["healthcheck"]["timeout"])
    assert timeout is not None
    assert int(timeout.group(1)) > HEALTH_TIMEOUT_SECONDS
