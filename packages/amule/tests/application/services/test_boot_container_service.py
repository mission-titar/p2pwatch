"""BootContainerService: each step from the boot settings, port-sync's state last."""

import hashlib
from dataclasses import replace

import pytest

from p2pwatch_amule.application.services.boot_container_service import BootContainerService
from p2pwatch_amule.domain.conf import reconcile_conf
from p2pwatch_amule.domain.identifiers import Gid, Uid
from p2pwatch_amule.domain.settings import BootSettings
from tests.fakes.adapters.driven.fake_account_provisioner import FakeAccountProvisioner
from tests.fakes.adapters.driven.fake_admin_password_setter import FakeAdminPasswordSetter
from tests.fakes.adapters.driven.fake_amule_conf_store import FakeAmuleConfStore
from tests.fakes.adapters.driven.fake_amuled_directory_preparer import FakeAmuledDirectoryPreparer
from tests.fakes.adapters.driven.fake_service_supervisor import FakeServiceSupervisor

DIGEST = hashlib.md5(b"hunter2").hexdigest()

BOOT_SETTINGS = BootSettings(
    uid=Uid(1000),
    gid=Gid(1001),
    ec_password="hunter2",
    api_password="s3cret",
    port_sync_enabled=False,
)


class BootContainerServiceOnFakes:
    """A BootContainerService over the package's fakes, each recording into one action list."""

    def __init__(self) -> None:
        self.actions: list[str] = []
        self.amule_conf = FakeAmuleConfStore(self.actions)
        self.boot_container_service = BootContainerService(
            account_provisioner=FakeAccountProvisioner(self.actions),
            amuled_directory_preparer=FakeAmuledDirectoryPreparer(self.actions),
            amule_conf_reader=self.amule_conf,
            amule_conf_writer=self.amule_conf,
            admin_password_setter=FakeAdminPasswordSetter(self.actions),
            service_supervisor=FakeServiceSupervisor(self.actions),
        )


def test_each_step_runs_as_puid_and_pgid_in_order_port_sync_last() -> None:
    on_fakes = BootContainerServiceOnFakes()

    on_fakes.boot_container_service.boot_container(BOOT_SETTINGS)

    # The password follows the directories: amuleapi writes under .aMule as PUID:PGID.
    assert on_fakes.actions == [
        "account 1000:1001",
        "directories 1000:1001",
        "read amule.conf",
        "write amule.conf as 1000:1001",
        "admin password s3cret as 1000:1001",
        "disable port-sync",
    ]


def test_first_boot_writes_the_minimal_conf() -> None:
    on_fakes = BootContainerServiceOnFakes()

    on_fakes.boot_container_service.boot_container(BOOT_SETTINGS)

    assert on_fakes.amule_conf.conf == reconcile_conf(None, ec_digest=DIGEST)


def test_an_existing_conf_is_reconciled_not_replaced() -> None:
    on_fakes = BootContainerServiceOnFakes()
    existing_conf = "[eMule]\nMaxUpload=42\n\n[ExternalConnect]\nECPassword=dead\n"
    on_fakes.amule_conf.conf = existing_conf

    on_fakes.boot_container_service.boot_container(BOOT_SETTINGS)

    assert on_fakes.amule_conf.conf == reconcile_conf(existing_conf, ec_digest=DIGEST)


@pytest.mark.parametrize("api_password", ["s3cret", "mot de passé"])
def test_the_admin_password_is_the_one_given(api_password: str) -> None:
    on_fakes = BootContainerServiceOnFakes()

    on_fakes.boot_container_service.boot_container(
        replace(BOOT_SETTINGS, api_password=api_password)
    )

    assert f"admin password {api_password} as 1000:1001" in on_fakes.actions


def test_port_sync_on_is_enabled() -> None:
    on_fakes = BootContainerServiceOnFakes()

    on_fakes.boot_container_service.boot_container(replace(BOOT_SETTINGS, port_sync_enabled=True))

    assert on_fakes.actions[-1] == "enable port-sync"
