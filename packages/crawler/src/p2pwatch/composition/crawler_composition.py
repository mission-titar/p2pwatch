"""Composition root: loads the config, enters in one ``async with`` the resources the process's
composer builds, then runs the crawl its composer builds on them."""

import asyncio
import logging
import sqlite3
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path, PurePath

from p2pwatch.adapters.driven.asyncio_shutdown_deadline import AsyncioShutdownDeadline
from p2pwatch.adapters.driven.config.crawler_config import load_config
from p2pwatch.adapters.driven.persistence_sqlite.errors import OpeningInterruptedError
from p2pwatch.application.ports.driving.crawler_runner import CrawlerRunner
from p2pwatch.application.steps.last_resort_at_run_end import LastResortAtRunEnd
from p2pwatch.composition.process_composer import ProcessComposer
from p2pwatch.composition.served_webui import serve_webui

_logger = logging.getLogger(__name__)

_AMULE_API_TIMEOUT_SECONDS = 10.0


def _print_progress(message: str) -> None:
    """Human shutdown line on stderr (spec §6: observable progress, outside logging)."""
    print(message, file=sys.stderr, flush=True)


@asynccontextmanager
async def closing_database(connection: sqlite3.Connection) -> AsyncIterator[sqlite3.Connection]:
    """``contextlib.closing`` for an ``async with``, which takes no synchronous context manager."""
    try:
        yield connection
    finally:
        connection.close()


class CrawlerComposition(CrawlerRunner):
    """Loads the config, then assembles and runs the crawler it describes (composition root)."""

    def __init__(
        self,
        *,
        webui_address: tuple[str, int],
        amule_api_address: tuple[str, int],
        env: Mapping[str, str],
        root_logger: logging.Logger,
        amule_api_timeout_seconds: float = _AMULE_API_TIMEOUT_SECONDS,
    ) -> None:
        self._webui_address = webui_address
        self._amule_api_address = amule_api_address
        self._env = env
        self._root_logger = root_logger
        self._amule_api_timeout_seconds = amule_api_timeout_seconds

    async def run_crawler(
        self, *, config_path: PurePath, targets_path: PurePath, matcher_path: PurePath
    ) -> None:
        """Opens the resources in one ``async with``, runs ``CrawlerLifecycle`` in it to shutdown,
        then closes them in the reverse order.

        Only the shutdown is bounded, from its request: an overrun raises
        ``ShutdownDeadlineError`` once all is closed, and the process still held
        ``LAST_RESORT_MARGIN_SECONDS`` past the deadline, counted from the request or the run's
        error, exits.
        """
        config = load_config(
            Path(config_path),
            targets_path=Path(targets_path),
            matcher_path=Path(matcher_path),
            env=self._env,
        )
        crawler_config = config.crawler_config
        self._root_logger.setLevel(crawler_config.observability.log_level)
        # Startup version line (spec 2026-07-10-git-driven-versioning): the number baked into the
        # installed wheel by the build (setuptools-scm / SETUPTOOLS_SCM_PRETEND_VERSION), so an
        # operator can correlate a running node to a release.
        _logger.info("p2pwatch version %s", version("p2pwatch"))
        composer = ProcessComposer(
            config,
            loop=asyncio.get_running_loop(),
            webui_address=self._webui_address,
            amule_api_address=self._amule_api_address,
            amule_api_timeout_seconds=self._amule_api_timeout_seconds,
        )
        try:
            # Opened in this order, closed in the reverse: the signal handlers go last.
            async with (
                composer.posix_process,
                # Entered disarmed, the steady state unbounded: armed at the shutdown's request.
                AsyncioShutdownDeadline(
                    deadline_seconds=crawler_config.shutdown_deadline_seconds,
                    run_state_reader=composer.run_state_store,
                ),
                closing_database(
                    composer.connector.open_catalog(Path(crawler_config.catalog_db_path))
                ) as catalog,
                closing_database(
                    composer.connector.open_local(Path(crawler_config.local_db_path))
                ) as local,
                serve_webui(composer.webui_thread) as webui,
                # Tolerates amuled down and a refused password.
                composer.amule_client(local) as amule_client,
                # Its exit comes first: a run ended by an error closes within the last resort too.
                LastResortAtRunEnd(composer.exit_timer, delay=composer.last_resort_delay),
            ):
                # The one construction that writes: local.db's, at the node's first start.
                node_id = composer.resolve_node_id(local)
                crawl = composer.crawl(
                    catalog=catalog,
                    local=local,
                    amule_client=amule_client,
                    webui=webui,
                    node_id=node_id,
                )
                for supervised in crawl.works:
                    seconds = supervised.time_limit.total_seconds()
                    _logger.debug("%s: time limit %g s", supervised.work, seconds)
                await crawl.lifecycle.run()
                _print_progress("Workers stopped.")
                _print_progress("amuled session closing…")
        except OpeningInterruptedError as interruption:
            _print_progress(f"Shutdown requested during the start: {interruption}; exiting.")
        else:
            _print_progress("Databases closed: exiting.")
