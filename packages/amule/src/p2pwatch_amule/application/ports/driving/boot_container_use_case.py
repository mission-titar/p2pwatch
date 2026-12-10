"""``BootContainerUseCase``: prepares the aMule container, once, as root, before s6 starts."""

from abc import ABC, abstractmethod

from p2pwatch_amule.domain.settings import BootSettings


class BootContainerUseCase(ABC):
    """Prepares the container from its boot settings."""

    @abstractmethod
    def boot_container(self, boot_settings: BootSettings) -> None:
        """Provisions amule's account and directories, its conf and API password as
        ``boot_settings`` give them, then turns port-sync on or off."""
