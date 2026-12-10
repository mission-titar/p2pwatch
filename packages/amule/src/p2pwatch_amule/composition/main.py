"""``python -m p2pwatch_amule``'s entry: parses the command line, then builds and runs the
subcommand it names."""

import grp
import logging
import os
import pwd
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import assert_never
from urllib.request import ProxyHandler, build_opener

from p2pwatch_amule.adapters.driven.amule_api_admin_password_setter import (
    AmuleApiAdminPasswordSetter,
)
from p2pwatch_amule.adapters.driven.amule_api_health_client import AmuleApiHealthClient
from p2pwatch_amule.adapters.driven.posix_account_provisioner import PosixAccountProvisioner
from p2pwatch_amule.adapters.driven.posix_amule_conf_store import PosixAmuleConfStore
from p2pwatch_amule.adapters.driven.posix_amuled_directory_preparer import (
    PosixAmuledDirectoryPreparer,
)
from p2pwatch_amule.adapters.driven.s6_service_supervisor import S6ServiceSupervisor
from p2pwatch_amule.adapters.driven.system_monotonic_clock import SystemMonotonicClock
from p2pwatch_amule.adapters.driving.cli.argparse_command_line import (
    ArgparseCommandLine,
    BootArguments,
    HealthArguments,
    PortSyncArguments,
)
from p2pwatch_amule.application.services.boot_container_service import BootContainerService
from p2pwatch_amule.application.services.check_api_health_service import CheckApiHealthService
from p2pwatch_amule.composition.port_sync_composition import PortSyncComposition
from p2pwatch_amule.domain.conf import INCOMING_DIRECTORY, TEMP_DIRECTORY

_HOME_DIRECTORY = Path("/home/amule")
_CONFIG_DIRECTORY = _HOME_DIRECTORY / ".aMule"
_AMULE_CONF_PATH = _CONFIG_DIRECTORY / "amule.conf"
_PORT_SYNC_SERVICE_DIRECTORY = Path("/etc/services.d/port-sync")
AMULE_API_URL = "http://127.0.0.1:4711"
_AMULE_API_HEALTH_TIMEOUT_SECONDS = 2  # under the compose healthcheck's 3 s timeout


def main(
    argv: Sequence[str], *, env: Mapping[str, str], root_logger: logging.Logger, amule_api_url: str
) -> int:
    """Runs the subcommand ``argv`` names in the environment ``env`` on the amuleapi at
    ``amule_api_url``, logging through ``root_logger``."""
    command_line = ArgparseCommandLine(root_logger=root_logger)
    arguments = command_line.parse_arguments(argv)
    match arguments:
        case BootArguments():
            amule_conf_store = PosixAmuleConfStore(
                amule_conf_path=_AMULE_CONF_PATH, change_owner=os.chown
            )
            boot_container_service = BootContainerService(
                account_provisioner=PosixAccountProvisioner(
                    home_directory=_HOME_DIRECTORY,
                    run_command=subprocess.run,
                    find_group=grp.getgrnam,
                    find_user=pwd.getpwnam,
                ),
                amuled_directory_preparer=PosixAmuledDirectoryPreparer(
                    # The mount points are the directories reconcile_conf writes into amule.conf.
                    owned_directories=[
                        _HOME_DIRECTORY,
                        _CONFIG_DIRECTORY,
                        Path(INCOMING_DIRECTORY),
                        Path(TEMP_DIRECTORY),
                    ],
                    change_owner=os.chown,
                ),
                amule_conf_reader=amule_conf_store,
                amule_conf_writer=amule_conf_store,
                admin_password_setter=AmuleApiAdminPasswordSetter(
                    config_directory=_CONFIG_DIRECTORY,
                    home_directory=_HOME_DIRECTORY,
                    env=env,
                    run_command=subprocess.run,
                ),
                service_supervisor=S6ServiceSupervisor(
                    port_sync_service_directory=_PORT_SYNC_SERVICE_DIRECTORY
                ),
            )
            return command_line.boot(env, boot_container_use_case=boot_container_service)
        case PortSyncArguments():
            port_sync = PortSyncComposition(
                env=env,
                gluetun_url_opener=build_opener(),  # through the environment's proxies, if any
                amule_api_url=amule_api_url,
                # loopback, never through a proxy
                amule_api_url_opener=build_opener(ProxyHandler({})),
                monotonic_clock=SystemMonotonicClock(),
            )
            with command_line.exit_status_of_port_sync() as exit_status:
                port_sync.run()
            return exit_status.code
        case HealthArguments():
            return command_line.health(
                CheckApiHealthService(
                    api_health_client=AmuleApiHealthClient(
                        api_url=amule_api_url,
                        timeout_seconds=_AMULE_API_HEALTH_TIMEOUT_SECONDS,
                        # loopback, never through a proxy
                        url_opener=build_opener(ProxyHandler({})),
                    )
                )
            )
        case _:
            assert_never(arguments)  # pragma: no cover
