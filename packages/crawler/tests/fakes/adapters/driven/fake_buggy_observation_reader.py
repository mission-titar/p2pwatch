from p2pwatch.application.ports.driven.observation_reader import ObservationReader
from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.observation import FileObservation


class FakeBuggyObservationReader(ObservationReader):
    """Another reader's reads, a bug raised reading the filenames of each of ``buggy_files``, and
    kept in ``bugs``."""

    def __init__(self, reader: ObservationReader, *, buggy_files: frozenset[str]) -> None:
        self._reader = reader
        self._buggy_files = buggy_files
        self.bugs: list[RuntimeError] = []

    def read_latest_observation(self, file: FileKey) -> FileObservation | None:
        return self._reader.read_latest_observation(file)

    def read_best_observation(self, file: FileKey) -> FileObservation | None:
        return self._reader.read_best_observation(file)

    def read_known_filenames(self, file: FileKey) -> tuple[str, ...]:
        if file.native_id in self._buggy_files:
            self.bugs.append(RuntimeError(f"bug on {file.native_id[:4]}"))
            raise self.bugs[-1]
        return self._reader.read_known_filenames(file)
