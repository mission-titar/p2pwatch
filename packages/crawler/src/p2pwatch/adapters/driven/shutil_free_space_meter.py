"""``ShutilFreeSpaceMeter``: ``FreeSpaceMeter`` over ``shutil.disk_usage`` (one ``statvfs``)."""

from pathlib import PurePath
from shutil import disk_usage

from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter
from p2pwatch.domain.inaccessible_path_error import InaccessiblePathError


class ShutilFreeSpaceMeter(FreeSpaceMeter):
    """Free bytes of the filesystem holding a directory. No file is opened, no tree is walked."""

    def free_bytes(self, directory: PurePath) -> int:
        try:
            return disk_usage(directory).free
        except OSError as error:
            raise InaccessiblePathError(
                f"free space of {directory} unknown: {error.strerror}"
            ) from error
