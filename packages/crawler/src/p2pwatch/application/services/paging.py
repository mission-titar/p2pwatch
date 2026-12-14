"""A listing's pages: how many rows one reads, which bounds a page's cost as ``MAX_INTERVAL_SPAN``
does, and which page it reads for the one asked."""

PAGE_SIZE = 50
_MAX_OFFSET = 2**63 - 1


def page_to_read(page: int) -> int:
    """The page a listing reads for ``page``: the first where its offset passes SQLite's 64-bit
    integer, the largest OFFSET it binds."""
    return page if (page - 1) * PAGE_SIZE <= _MAX_OFFSET else 1
