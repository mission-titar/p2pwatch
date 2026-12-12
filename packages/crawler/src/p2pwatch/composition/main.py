"""``python -m p2pwatch``'s entry: parses the command line, then builds and runs the subcommand
it names."""

import asyncio
import ctypes
import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import assert_never
from urllib.request import ProxyHandler, build_opener

from p2pwatch.adapters.driven.asyncio_monotonic_clock import AsyncioMonotonicClock
from p2pwatch.adapters.driven.asyncio_shutdown_request_store import AsyncioShutdownRequestStore
from p2pwatch.adapters.driven.config.filesystem_config_checker import FilesystemConfigChecker
from p2pwatch.adapters.driven.filesystem_catalog_finder import FilesystemCatalogFinder
from p2pwatch.adapters.driven.glibc_memory_releaser import GlibcMemoryReleaser
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_catalog_copier import SqliteCatalogCopier
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_database_connector import (
    SqliteDatabaseConnector,
)
from p2pwatch.adapters.driven.persistence_sqlite.sqlite_pre_migration_copier import (
    SqlitePreMigrationCopier,
)
from p2pwatch.adapters.driven.shutil_free_space_meter import ShutilFreeSpaceMeter
from p2pwatch.adapters.driven.stdlib_logger import StdlibLogger
from p2pwatch.adapters.driven.system_wall_clock import SystemWallClock
from p2pwatch.adapters.driven.threading_ticker import ThreadingTicker
from p2pwatch.adapters.driven.urllib_health_endpoint_client import UrllibHealthEndpointClient
from p2pwatch.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    CrawlArguments,
    HealthArguments,
    MergeArguments,
    ValidateConfigArguments,
)
from p2pwatch.application.services.check_health_service import CheckHealthService
from p2pwatch.application.services.merge_catalogs_service import MergeCatalogsService
from p2pwatch.application.services.validate_config_service import ValidateConfigService
from p2pwatch.composition.crawler_composition import CrawlerComposition

# 8080, not 80: an unprivileged process cannot bind a port below 1024 under ``cap_drop: ALL``.
WEBUI_PORT = 8080
HEALTH_TIMEOUT_SECONDS = 2  # under the 3 s timeout of compose's healthcheck
# aMule's service in the direct variant, a network alias of its VPN sidecar in the vpn one.
_AMULE_API_ADDRESS = ("ed2k", 4711)


def main(
    argv: Sequence[str],
    *,
    env: Mapping[str, str],
    cwd: Path,
    root_logger: logging.Logger,
    webui_port: int,
) -> int:
    """Runs the subcommand ``argv`` names in the environment ``env`` and the directory ``cwd``,
    logging through ``root_logger``, its webui served and asked on ``webui_port``."""
    command_line = ArgparseCommandLine(root_logger=root_logger, cwd=cwd)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case CrawlArguments():
            crawler = CrawlerComposition(
                config_path=arguments.config_path,
                targets_path=arguments.targets_path,
                matcher_path=arguments.matcher_path,
                # 0.0.0.0: Docker cannot route a published port to the container's loopback.
                webui_address=("0.0.0.0", webui_port),
                amule_api_address=_AMULE_API_ADDRESS,
                env=env,
                root_logger=root_logger,
            )
            with command_line.exit_status_of_crawl() as exit_status:
                asyncio.run(crawler.run())
            return exit_status.code
        case ValidateConfigArguments():
            return command_line.validate_config(
                arguments,
                validate_config_use_case=ValidateConfigService(FilesystemConfigChecker(env)),
            )
        case MergeArguments():
            ticker = ThreadingTicker(AsyncioMonotonicClock())
            merge_catalogs_service = MergeCatalogsService(
                FilesystemCatalogFinder(),
                catalog_copier=SqliteCatalogCopier(
                    SqliteDatabaseConnector(
                        SqlitePreMigrationCopier(
                            SystemWallClock(),
                            ticker=ticker,
                            free_space_meter=ShutilFreeSpaceMeter(),
                            link=os.link,
                        ),
                        ticker=ticker,
                        free_space_meter=ShutilFreeSpaceMeter(),
                        # None: the process's own symbols, the C library's included.
                        memory_releaser=GlibcMemoryReleaser(ctypes.CDLL(None)),
                        # Nothing requests it: a merge keeps Python's own Ctrl-C.
                        shutdown_request_reader=AsyncioShutdownRequestStore(),
                    )
                ),
                logger=StdlibLogger(MergeCatalogsService.__module__),
            )
            return command_line.merge(arguments, merge_catalogs_use_case=merge_catalogs_service)
        case HealthArguments():
            return command_line.health(
                CheckHealthService(
                    health_endpoint_client=UrllibHealthEndpointClient(
                        url=f"http://127.0.0.1:{webui_port}/health",
                        timeout_seconds=HEALTH_TIMEOUT_SECONDS,
                        # loopback, never through a proxy
                        url_opener=build_opener(ProxyHandler({})),
                    )
                )
            )
        case _:
            assert_never(arguments)  # pragma: no cover
