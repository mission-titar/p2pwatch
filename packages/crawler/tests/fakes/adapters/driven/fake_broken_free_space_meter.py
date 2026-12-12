from pathlib import PurePath

from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter
from p2pwatch.domain.inaccessible_path_error import InaccessiblePathError


class FakeBrokenFreeSpaceMeter(FreeSpaceMeter):
    """Cannot measure the output directory, as when its mount is missing."""

    def free_bytes(self, directory: PurePath) -> int:
        raise InaccessiblePathError(f"free space of {directory} unknown")
