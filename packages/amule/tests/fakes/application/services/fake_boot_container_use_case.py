from typing import Protocol

from p2pwatch_amule.application.ports.driving.boot_container_use_case import BootContainerUseCase
from p2pwatch_amule.domain.settings import BootSettings


class BootCallback(Protocol):
    def __call__(self) -> None: ...


class FakeBootContainerUseCase(BootContainerUseCase):
    """Records the settings of each boot, after calling ``on_boot``."""

    def __init__(self) -> None:
        self.boot_settings: list[BootSettings] = []
        self.on_boot: BootCallback = lambda: None

    def boot_container(self, boot_settings: BootSettings) -> None:
        self.on_boot()
        self.boot_settings.append(boot_settings)
