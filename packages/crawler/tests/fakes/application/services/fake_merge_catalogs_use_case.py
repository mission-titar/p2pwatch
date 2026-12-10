from collections.abc import Sequence
from pathlib import PurePath
from typing import Protocol

from p2pwatch.application.ports.driving.merge_catalogs_use_case import (
    ListedSourceCatalog,
    MergeCatalogsUseCase,
    NewCatalog,
)
from p2pwatch.domain.merge_error import MergeError


class MergeCallback(Protocol):
    def __call__(self) -> None: ...


class FakeMergeCatalogsUseCase(MergeCatalogsUseCase):
    """Records each merge, after calling ``on_merge``, and raises ``refusal`` when given one."""

    def __init__(self, refusal: MergeError | None = None) -> None:
        self.merges: list[tuple[list[PurePath], NewCatalog | ListedSourceCatalog]] = []
        self.on_merge: MergeCallback = lambda: None
        self._refusal = refusal

    def merge_catalogs(
        self, source_catalogs: Sequence[PurePath], *, destination: NewCatalog | ListedSourceCatalog
    ) -> None:
        self.on_merge()
        self.merges.append((list(source_catalogs), destination))
        if self._refusal is not None:
            raise self._refusal
