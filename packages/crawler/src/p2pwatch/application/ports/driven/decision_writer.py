"""``DecisionWriter``: appends the matcher's decisions to the catalog, append-only (spec
data-model §4); synchronous, as every catalog port (spec data-model §3)."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from p2pwatch.domain.file_target_decision import DatedDecision, FileTargetDecision


class DecisionWriter(ABC):
    """Appends the matcher's decisions on a file, per target."""

    @abstractmethod
    def record_decisions(
        self, dated_decisions: Sequence[DatedDecision[FileTargetDecision]]
    ) -> None:
        """Appends ``dated_decisions`` in one transaction, a retraction as a ``retracted`` row,
        since the catalog deletes nothing; a ``StoreError``, a file never observed's included,
        writes none of them."""
