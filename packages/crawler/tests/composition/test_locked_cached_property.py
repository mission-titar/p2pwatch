"""``LockedCachedProperty``: a piece built at its first read and kept, once though two threads read
it first at once, as the run and the webui's thread read the process's composer."""

import threading
from typing import cast

from p2pwatch.composition.locked_cached_property import LockedCachedProperty

# Far beyond what a thread takes to read a piece: only a reader held for good reaches it.
_WAIT_SECONDS = 5.0
# How long the second reader reads while the first builds: one past the lock builds meanwhile.
_SECOND_READ_SECONDS = 0.2


class _Pieces:
    """A composer's pieces, each build counted; ``held``'s build holds until ``released``."""

    held: object
    inner: object
    outer: tuple[object]
    flaky: object

    def __init__(self) -> None:
        self.held_builds = 0
        self.held_reads: list[object] = []
        self.building = threading.Event()
        self.released = threading.Event()
        self.inner_builds = 0
        self.outer_reads: list[tuple[object]] = []
        self.flaky_builds = 0
        self.flaky_reads: list[object] = []
        self.flaky_raised: list[str] = []
        self.flaky_read = threading.Semaphore(0)
        self.flaky_readers_released = threading.Event()

    def build_held(self) -> object:
        self.held_builds += 1
        self.building.set()
        self.released.wait(_WAIT_SECONDS)
        return object()

    def build_inner(self) -> object:
        self.inner_builds += 1
        return object()

    def build_outer(self) -> tuple[object]:
        return (self.inner,)

    def build_flaky(self) -> object:
        self.flaky_builds += 1
        if self.flaky_builds == 1:
            raise RuntimeError("a builder's bug")
        return object()

    def read_held(self) -> None:
        self.held_reads.append(self.held)

    def read_outer(self) -> None:
        self.outer_reads.append(self.outer)

    def read_flaky(self) -> None:
        try:
            self.flaky_reads.append(self.flaky)
        except RuntimeError as error:
            self.flaky_raised.append(str(error))
        self.flaky_read.release()
        # Alive until released: a thread started later may take an ended one's id, an RLock's owner.
        self.flaky_readers_released.wait(_WAIT_SECONDS)


def _locked_pieces() -> _Pieces:
    """Pieces whose class is made now, each builder a piece: Python names a descriptor at its
    class's creation, which a class written in this module meets at the import, before any test."""
    pieces_class = type(
        "LockedPieces",
        (_Pieces,),
        {
            "held": LockedCachedProperty(_Pieces.build_held),
            "inner": LockedCachedProperty(_Pieces.build_inner),
            "outer": LockedCachedProperty(_Pieces.build_outer),
            "flaky": LockedCachedProperty(_Pieces.build_flaky),
        },
    )
    return cast(type[_Pieces], pieces_class)()


def test_two_threads_reading_a_piece_first_at_once_build_it_once() -> None:
    pieces = _locked_pieces()
    first, second = (threading.Thread(target=pieces.read_held, daemon=True) for _ in range(2))

    first.start()
    pieces.building.wait(_WAIT_SECONDS)
    second.start()
    second.join(_SECOND_READ_SECONDS)
    pieces.released.set()
    first.join(_WAIT_SECONDS)
    second.join(_WAIT_SECONDS)

    assert pieces.held_builds == 1
    assert len(pieces.held_reads) == 2 and pieces.held_reads[0] is pieces.held_reads[1]


def test_a_piece_built_from_another_of_its_composer_reads_it_built_once() -> None:
    pieces = _locked_pieces()
    # On a thread of its own, so that a read held for good fails instead of holding the run.
    reader = threading.Thread(target=pieces.read_outer, daemon=True)

    reader.start()
    reader.join(_WAIT_SECONDS)

    # Counted first: reading ``inner`` here would wait on a lock held for good.
    assert pieces.inner_builds == 1
    assert pieces.outer_reads == [(pieces.inner,)]


def test_a_piece_whose_build_raised_is_built_again_at_its_next_read() -> None:
    pieces = _locked_pieces()

    # Each read on a thread of its own: a lock the raising build kept holds the second alone.
    readers = [threading.Thread(target=pieces.read_flaky, daemon=True) for _ in range(2)]
    for reader in readers:
        reader.start()
        pieces.flaky_read.acquire(timeout=_WAIT_SECONDS)
    pieces.flaky_readers_released.set()
    for reader in readers:
        reader.join(_WAIT_SECONDS)

    assert pieces.flaky_raised == ["a builder's bug"]
    assert (len(pieces.flaky_reads), pieces.flaky_builds) == (1, 2)
