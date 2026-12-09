from p2pwatch_amule.application.ports.driving.container_booter import ContainerBooter
from p2pwatch_amule.domain.settings import BootSettings


class FakeContainerBooter(ContainerBooter):
    """Records the settings of each boot."""

    def __init__(self) -> None:
        self.boot_settings: list[BootSettings] = []

    def boot_container(self, boot_settings: BootSettings) -> None:
        self.boot_settings.append(boot_settings)
