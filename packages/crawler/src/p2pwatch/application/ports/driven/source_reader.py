"""``SourceReader``: reads the sources the catalog recorded."""

from abc import ABC, abstractmethod

from p2pwatch.domain.file_key import FileKey
from p2pwatch.domain.identifiers import SourceId
from p2pwatch.domain.known_source import KnownSource
from p2pwatch.domain.sharing_period import PeriodWindow, SharingPeriod
from p2pwatch.domain.source_history import SourceHistory, SourceNameHistory


class SourceReader(ABC):
    """Reads the sources from any thread: one passes ``search_text`` when its user hash starts with
    it or a name it carried holds it, as typed, case, accents and ligatures ignored; a read that
    fails raises ``StoreError``."""

    @abstractmethod
    def read_known_sources(
        self, *, search_text: str | None, limit: int, offset: int
    ) -> tuple[KnownSource, ...]:
        """The sources with a user hash passing ``search_text``, last seen first, then on
        ``source_id`` ascending: at most ``limit`` of them from ``offset``."""

    @abstractmethod
    def read_source_count(self, *, search_text: str | None) -> int:
        """How many sources ``read_known_sources`` pages through for this ``search_text``."""

    @abstractmethod
    def read_source_history(
        self, source_id: SourceId, *, limit: int, offset: int, window: PeriodWindow
    ) -> SourceHistory | None:
        """The source's names whenever read, at most ``limit`` from ``offset``, and its periods
        over its observations in ``window`` alone; ``None`` for a source never recorded."""

    @abstractmethod
    def read_source_name_history(
        self, source_name: str, *, limit: int, offset: int, window: PeriodWindow
    ) -> SourceNameHistory | None:
        """The name's sources whenever read, at most ``limit`` from ``offset``, its periods without
        a user hash over their observations in ``window`` alone; ``None`` if no reading carried
        it."""

    @abstractmethod
    def read_sharing_periods(
        self, file: FileKey, *, window: PeriodWindow
    ) -> tuple[SharingPeriod, ...]:
        """The file's sharing periods over its observations in ``window`` alone, the latest started
        first."""
