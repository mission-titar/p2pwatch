"""What a store's contract needs to have its storage refuse a write."""

from abc import ABC, abstractmethod
from random import Random

# More than a page of storage holds: a write of it needs room a full storage has not left.
_LONG_TEXT_LENGTH = 1 << 16


class WriteRefusal(ABC):
    @abstractmethod
    def refuse_writes(self) -> None:
        """Makes the store's storage refuse every write from then on, full or read-only."""


def draw_long_text(randomness: Random) -> str:
    """A text of 64 Ki characters."""
    return "".join(randomness.choices("abcdefghijklmnopqrstuvwxyz", k=_LONG_TEXT_LENGTH))
