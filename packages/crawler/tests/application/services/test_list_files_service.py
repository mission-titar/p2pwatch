"""``ListFilesService``: a page of the catalog's files and their counts, in one read."""

from datetime import UTC, datetime

from p2pwatch.application.ports.driven.catalog_file_reader import CatalogFileReader
from p2pwatch.application.ports.driving.list_files_use_case import FileListing
from p2pwatch.application.services.list_files_service import ListFilesService
from p2pwatch.application.services.paging import PAGE_SIZE
from p2pwatch.domain.catalog_entry import CatalogEntry, CatalogEntrySort, SortDirection
from p2pwatch.domain.file_key import FileKey, Network
from p2pwatch.domain.identifiers import Keyword, NodeId
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import DecisionRecord
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.observation import FileObservation, ReportedFile
from tests.fakes.adapters.driven.fake_catalog_file_reader import FakeCatalogFileReader

_FILE = FileKey(network=Network.ED2K, native_id="a" * 32)
_ENTRY = CatalogEntry(
    file=_FILE,
    latest_observation=FileObservation(
        reported_file=ReportedFile(
            file=_FILE,
            filename="keroro_062a.avi",
            size_bytes=100,
            source_count=5,
            keyword=Keyword("keroro"),
        ),
        observed_at=datetime(2026, 10, 14, tzinfo=UTC),
        node_id=NodeId("n1"),
    ),
    decisions=(
        DecisionRecord(target_id=TargetId("062A"), rule_name="rule", tier=DecisionTier.DOWNLOAD),
    ),
)


def _reader(entry_count: int = 1) -> FakeCatalogFileReader:
    """Reads ``entry_count`` copies of one entry."""
    return FakeCatalogFileReader(
        catalog_entries=(_ENTRY,) * entry_count,
        matched_and_total_file_counts=(3, 7),
        file_count_by_tier={DecisionTier.DOWNLOAD: 3},
    )


def _list_files(reader: CatalogFileReader, *, page: int = 1) -> FileListing:
    return ListFilesService(reader).list_files(
        target_id=TargetId("062A"),
        tier=DecisionTier.DOWNLOAD,
        search_text="keroro",
        matched_only=True,
        sort=CatalogEntrySort.SIZE,
        direction=SortDirection.ASC,
        page=page,
    )


def test_the_listing_holds_the_page_read_and_the_counts_of_the_files_passing_the_filters() -> None:
    reader = _reader()

    listing = _list_files(reader)

    assert listing == FileListing(
        catalog_entries=(_ENTRY,),
        page=1,
        has_next_page=False,
        matched_file_count=3,
        total_file_count=7,
        file_count_by_tier={DecisionTier.DOWNLOAD: 3},
    )
    assert reader.calls == [
        (
            "read_catalog_entries",
            {
                "target_id": "062A",
                "tier": DecisionTier.DOWNLOAD,
                "search_text": "keroro",
                "matched_only": True,
                "sort": CatalogEntrySort.SIZE,
                "direction": SortDirection.ASC,
                "limit": PAGE_SIZE,
                "offset": 0,
            },
        ),
        (
            "read_matched_and_total_file_counts",
            {"target_id": "062A", "tier": DecisionTier.DOWNLOAD, "search_text": "keroro"},
        ),
        ("read_file_count_by_tier", {"target_id": "062A", "search_text": "keroro"}),
    ]


def test_a_page_starts_after_the_files_of_the_pages_before_it() -> None:
    reader = _reader()

    listing = _list_files(reader, page=3)

    assert reader.calls[0][1]["offset"] == 2 * PAGE_SIZE == 100
    assert listing.page == 3


def test_a_page_past_the_largest_offset_reads_the_first() -> None:
    reader = _reader()

    listing = _list_files(reader, page=10**20)

    assert (reader.calls[0][1]["offset"], listing.page) == (0, 1)


def test_only_a_full_page_offers_a_next_one() -> None:
    assert _list_files(_reader(PAGE_SIZE)).has_next_page
    assert not _list_files(_reader(PAGE_SIZE - 1)).has_next_page
