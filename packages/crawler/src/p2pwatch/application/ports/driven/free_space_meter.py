"""``FreeSpaceMeter`` port: free space on the filesystem holding a directory (disk-cap spec §1).

PORTS layer. The admission rule needs a MEASURED free-space figure, and ``statvfs`` is I/O:
the pure ``decide_download`` receives the number, it never reads it. Reading filesystem
metadata is not reading a file's bytes, so the "the crawler never reads the downloaded bytes"
invariant holds, and the mount that backs this is read-only.
"""

from abc import ABC, abstractmethod
from pathlib import PurePath


class FreeSpaceMeter(ABC):
    """Measures the free space left on the filesystem holding a directory, such as the download
    job's output directory."""

    @abstractmethod
    def free_bytes(self, directory: PurePath) -> int:
        """The free bytes of the filesystem holding ``directory``; a directory the filesystem
        refuses to examine raises ``InaccessiblePathError``."""
