from dataclasses import dataclass

from p2pwatch.application.ports.driving.list_files_use_case import FileListing, ListFilesUseCase
from p2pwatch.domain.catalog_entry import CatalogEntrySort, SortDirection
from p2pwatch.domain.matching.decision_tier import DecisionTier


@dataclass(kw_only=True, frozen=True)
class ListFilesCall:
    """The arguments of one ``list_files`` call."""

    target_id: str | None
    tier: DecisionTier | None
    search_text: str | None
    matched_only: bool
    sort: CatalogEntrySort
    direction: SortDirection
    page: int


class FakeListFilesUseCase(ListFilesUseCase):
    """Lists the files it is given, and keeps each call's arguments."""

    def __init__(self, file_listing: FileListing) -> None:
        self._file_listing = file_listing
        self.calls: list[ListFilesCall] = []

    def list_files(
        self,
        *,
        target_id: str | None,
        tier: DecisionTier | None,
        search_text: str | None,
        matched_only: bool,
        sort: CatalogEntrySort,
        direction: SortDirection,
        page: int,
    ) -> FileListing:
        call = ListFilesCall(
            target_id=target_id,
            tier=tier,
            search_text=search_text,
            matched_only=matched_only,
            sort=sort,
            direction=direction,
            page=page,
        )
        self.calls.append(call)
        return self._file_listing
