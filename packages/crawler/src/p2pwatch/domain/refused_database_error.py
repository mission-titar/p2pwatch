"""The error a database's opening raises for a file it cannot open or migrate, which the command
line prints in one line."""

from pathlib import PurePath

from p2pwatch.domain.store_error import StoreError


class RefusedDatabaseError(StoreError):
    """A database file its opening refused, such as one newer than the code or of random bytes:
    ``reason`` says why, the message names its file after it."""

    def __init__(self, reason: str, *, path: PurePath) -> None:
        super().__init__(f"{reason} ({path})")
        self.reason = reason
