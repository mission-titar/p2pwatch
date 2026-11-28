import itertools
from collections.abc import Iterator

from p2pwatch.application.ports.driven.catalog_scan_reader import CatalogScanReader
from p2pwatch.domain.observation import FileObservation


class FakeRaisingCatalogScanReader(CatalogScanReader):
    """Another scan, its generator raising ``error`` after ``files`` files, as on a row it cannot
    map."""

    def __init__(self, scan: CatalogScanReader, *, files: int, error: Exception) -> None:
        self._scan = scan
        self._files = files
        self._error = error

    def read_file_count(self) -> int:
        return self._scan.read_file_count()

    def iter_latest_observations(self) -> Iterator[FileObservation]:
        yield from itertools.islice(self._scan.iter_latest_observations(), self._files)
        raise self._error
