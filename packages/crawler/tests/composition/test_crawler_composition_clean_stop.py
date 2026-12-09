"""A clean stop of the assembled crawler, against the amuleapi fake: its lines on stderr."""

import asyncio
import logging
import signal
from pathlib import Path

import pytest
import yaml

from p2pwatch.composition.crawler_composition import CrawlerComposition
from tests.fakes.fake_amule_api import PASSWORD, FakeAmuleApi
from tests.fakes.fake_amule_api_server import FakeAmuleApiServer

_DEPLOY = Path(__file__).resolve().parents[4] / "deploy"
# Far beyond what the fake takes to see each step: only a broken assembly ever reaches it.
_WAIT_SECONDS = 10.0
# Among the lines uvicorn writes there too.
_STOP_LINES = ("Workers stopped.", "amuled session closing…", "Databases closed: exiting.")


@pytest.mark.asyncio
async def test_a_clean_stop_writes_its_three_lines_on_stderr_in_order(
    *, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    backoff = {"base_seconds": 2, "cap_seconds": 60, "factor": 2, "jitter_ratio": 0}
    config = {
        "shutdown_deadline_seconds": _WAIT_SECONDS,
        "search": {"keywords": ["keroro"], "backoff": backoff},
        "amule_api_password": "${AMULE_API_PASSWORD}",
        "catalog_db_path": str(tmp_path / "catalog.db"),
        "local_db_path": str(tmp_path / "local.db"),
    }
    (tmp_path / "crawler.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    default_sigterm = signal.getsignal(signal.SIGTERM)

    with FakeAmuleApiServer(FakeAmuleApi()) as server:
        crawler_composition = CrawlerComposition(
            webui_address=("127.0.0.1", 0),
            amule_api_address=(server.host, server.port),
            env={"AMULE_API_PASSWORD": PASSWORD},
            root_logger=logging.Logger("root"),
        )
        run = asyncio.create_task(
            crawler_composition.run_crawler(
                config_path=tmp_path / "crawler.yml",
                targets_path=_DEPLOY / "targets.yml",
                matcher_path=_DEPLOY / "matcher.yml",
            )
        )
        # The status read, a job's iteration: the supervisor runs.
        assert await asyncio.to_thread(
            server.wait_for,
            lambda api: any(request.url.path == "/api/v1/status" for request in api.requests),
            timeout_seconds=_WAIT_SECONDS,
        )
        assert signal.getsignal(signal.SIGTERM) is not default_sigterm  # else pytest would die
        signal.raise_signal(signal.SIGTERM)
        await asyncio.wait_for(run, _WAIT_SECONDS)

    stderr = capfd.readouterr().err.splitlines()
    assert [line for line in stderr if line in _STOP_LINES] == list(_STOP_LINES), stderr
