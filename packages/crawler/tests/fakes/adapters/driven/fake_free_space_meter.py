from pathlib import PurePath

from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter


class FakeFreeSpaceMeter(FreeSpaceMeter):
    """Measures the free bytes it is given, and keeps the directories it is asked about."""

    def __init__(self, free: int) -> None:
        self.free = free
        self.directories: list[PurePath] = []

    def free_bytes(self, directory: PurePath) -> int:
        self.directories.append(directory)
        return self.free
