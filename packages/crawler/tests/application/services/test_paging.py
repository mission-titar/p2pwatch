"""``page_to_read``: the page a listing reads, the first past the largest offset SQLite binds."""

from p2pwatch.application.services.paging import PAGE_SIZE, page_to_read

# SQLite's largest integer, 2**63 - 1, is the largest OFFSET it binds.
_LAST_PAGE = (2**63 - 1) // PAGE_SIZE + 1


def test_the_last_page_is_the_last_whose_offset_sqlite_binds() -> None:
    assert (_LAST_PAGE - 1) * PAGE_SIZE <= 2**63 - 1 < _LAST_PAGE * PAGE_SIZE


def test_a_page_up_to_the_last_one_sqlite_offsets_is_read_as_asked() -> None:
    assert [page_to_read(page) for page in (1, 3, _LAST_PAGE)] == [1, 3, _LAST_PAGE]


def test_a_page_past_the_last_one_sqlite_offsets_is_read_as_the_first() -> None:
    assert [page_to_read(page) for page in (_LAST_PAGE + 1, 10**20)] == [1, 1]
