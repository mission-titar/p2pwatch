"""``matcher.yml``'s 4.x keys a condition was named by, each refused naming its new name."""

from pathlib import PurePath
from typing import Any

import pytest

from p2pwatch.adapters.driven.config.matcher_config_schema import matcher_config_from_document
from p2pwatch.domain.invalid_config import InvalidConfigError

_FILE = PurePath("/srv/matcher.yml")
_RULE = {"name": "r", "tier": "catalog", "scope": "unattributed"}


def _problems(document: dict[str, Any]) -> list[tuple[str | None, str]]:
    with pytest.raises(InvalidConfigError) as raised:
        matcher_config_from_document(document, file_path=_FILE)
    return [(problem.key, problem.message) for problem in raised.value.problems]


def test_the_4x_tokens_key_is_one_problem_naming_conditions() -> None:
    document = {"tokens": {"a": {"keyword": "a"}}, "rules": [{**_RULE, "any": ["a"]}]}
    assert _problems(document) == [("tokens", "was renamed 'conditions', rename it in matcher.yml")]


def test_the_4x_token_key_of_a_reference_is_one_problem_naming_condition() -> None:
    document = {
        "conditions": {"a": {"keyword": "a"}},
        "rules": [{**_RULE, "all": [{"token": "a"}]}],
    }
    assert _problems(document) == [
        ("rules[0].all[0].token", "was renamed 'condition', rename it in matcher.yml")
    ]
