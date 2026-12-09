from vex_checks.application.ports.driven.code_rule_reader import CodeRuleReader


class FakeCodeRuleReader(CodeRuleReader):
    """Reads the code rules' ids it is given."""

    def __init__(self, code_rule_ids: set[str]) -> None:
        self._code_rule_ids = code_rule_ids

    def read_code_rule_ids(self) -> set[str]:
        return set(self._code_rule_ids)
