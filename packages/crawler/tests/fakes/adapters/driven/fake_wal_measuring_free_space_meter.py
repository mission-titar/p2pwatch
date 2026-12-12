from pathlib import Path, PurePath

from p2pwatch.application.ports.driven.free_space_meter import FreeSpaceMeter


class FakeWalMeasuringFreeSpaceMeter(FreeSpaceMeter):
    """Measures no free byte, and keeps the size of ``path``'s WAL at each measure."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.wal_bytes_measured: list[int] = []

    def free_bytes(self, directory: PurePath) -> int:
        self.wal_bytes_measured.append(Path(f"{self._path}-wal").stat().st_size)
        return 0
