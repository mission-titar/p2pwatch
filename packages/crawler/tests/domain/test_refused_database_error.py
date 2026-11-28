from pathlib import PurePath

from p2pwatch.domain.refused_database_error import RefusedDatabaseError
from p2pwatch.domain.store_error import StoreError


def test_a_refused_database_is_a_store_error() -> None:
    assert issubclass(RefusedDatabaseError, StoreError)


def test_a_refusal_names_its_file_after_its_reason() -> None:
    refusal = RefusedDatabaseError("file is not a database", path=PurePath("/data/catalog.db"))

    assert (str(refusal), refusal.reason) == (
        "file is not a database (/data/catalog.db)",
        "file is not a database",
    )
