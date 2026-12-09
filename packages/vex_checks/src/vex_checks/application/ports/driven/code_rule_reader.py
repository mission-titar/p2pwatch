from abc import ABC, abstractmethod


class CodeRuleReader(ABC):
    """Reads the ast-grep code rules, each backing the code claim of its advisory."""

    @abstractmethod
    def read_code_rule_ids(self) -> set[str]:
        """Each rule's id, the advisory id of the claim it backs."""
