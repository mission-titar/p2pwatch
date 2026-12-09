"""Per-target construction of matcher trees (cf. spec §8.5, construction part).

PURE domain. From a VALIDATED :class:`MatcherConfig` (DAG, depth and regexes checked by
``validation.cross_value_problems``) and a :class:`TargetSegment`, builds the :class:`Matcher`
tree of each named condition and each rule. Regexes are interpolated and compiled PER TARGET;
coverages bound to ``target.title`` (with overrides at point of use); keyword/attr_between
are static.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import assert_never

from p2pwatch.domain.matching.combinators import (
    AllMatcher,
    AnyMatcher,
    Matcher,
    NotMatcher,
)
from p2pwatch.domain.matching.config import (
    AllDefinition,
    AnyDefinition,
    AttributeBetweenDefinition,
    ConditionDefinition,
    ConditionReference,
    CoverageDefinition,
    KeywordDefinition,
    MatcherConfig,
    NotDefinition,
    Operand,
    RegexDefinition,
    Rule,
)
from p2pwatch.domain.matching.interpolation import interpolate
from p2pwatch.domain.matching.matchers import (
    AttributeBetweenMatcher,
    CoverageMatcher,
    KeywordMatcher,
    RegexMatcher,
)
from p2pwatch.domain.matching.models import TargetSegment

# Config keyword designating the target's title as the coverage reference (§8.5).
_TITLE_KEYWORD = "title"


@dataclass(kw_only=True, frozen=True)
class ResolvedTarget:
    """Matcher trees built for a target: named conditions + rules, by name."""

    target: TargetSegment
    matcher_by_condition_name: Mapping[str, Matcher]
    matcher_by_rule_name: Mapping[str, Matcher]


class MatcherResolver:
    """Builds the :class:`Matcher` trees of a validated config, per target."""

    def __init__(self, config: MatcherConfig) -> None:
        self.config = config

    def resolve_condition(
        self,
        name: str,
        *,
        target: TargetSegment,
        min_coverage_override: float | None = None,
        min_similarity_override: float | None = None,
    ) -> Matcher:
        """Builds the matcher of condition ``name`` for ``target`` (coverage overrides)."""
        return self._build_definition(
            self.config.conditions[name],
            target=target,
            min_coverage_override=min_coverage_override,
            min_similarity_override=min_similarity_override,
        )

    def resolve_rule(self, rule: Rule, *, target: TargetSegment) -> Matcher:
        """Builds the matcher of a rule's condition expression for ``target``."""
        return self._build_definition(
            rule.expression, target=target, min_coverage_override=None, min_similarity_override=None
        )

    def resolve_target(self, target: TargetSegment) -> ResolvedTarget:
        """Builds all the trees (conditions + rules) for ``target``."""
        conditions = {
            name: self.resolve_condition(name, target=target) for name in self.config.conditions
        }
        rules = {rule.name: self.resolve_rule(rule, target=target) for rule in self.config.rules}
        return ResolvedTarget(
            target=target, matcher_by_condition_name=conditions, matcher_by_rule_name=rules
        )

    def _build_operand(
        self,
        operand: Operand,
        *,
        target: TargetSegment,
    ) -> Matcher:
        if isinstance(operand, str):
            return self.resolve_condition(operand, target=target)
        if isinstance(operand, ConditionReference):
            return self.resolve_condition(
                operand.name,
                target=target,
                min_coverage_override=operand.min_coverage,
                min_similarity_override=operand.min_similarity,
            )
        return self._build_definition(
            operand, target=target, min_coverage_override=None, min_similarity_override=None
        )

    def _build_definition(
        self,
        condition_definition: ConditionDefinition,
        *,
        target: TargetSegment,
        min_coverage_override: float | None,
        min_similarity_override: float | None,
    ) -> Matcher:
        match condition_definition:
            case KeywordDefinition(phrase=phrase):
                return KeywordMatcher(phrase)
            case RegexDefinition(pattern=pattern, flags=flags):
                return RegexMatcher(interpolate(pattern, target=target), flags=flags)
            case CoverageDefinition(
                reference=reference, min_coverage=min_coverage, min_similarity=min_similarity
            ):
                reference_text = target.title if reference == _TITLE_KEYWORD else reference
                return CoverageMatcher(
                    reference=reference_text,
                    min_coverage=(
                        min_coverage if min_coverage_override is None else min_coverage_override
                    ),
                    min_similarity=(
                        min_similarity
                        if min_similarity_override is None
                        else min_similarity_override
                    ),
                )
            case AttributeBetweenDefinition(attr=attr, min_bound=min_bound, max_bound=max_bound):
                return AttributeBetweenMatcher(attr, min_bound=min_bound, max_bound=max_bound)
            case AllDefinition(operands=operands):
                return AllMatcher(tuple(self._build_operand(op, target=target) for op in operands))
            case AnyDefinition(operands=operands):
                return AnyMatcher(tuple(self._build_operand(op, target=target) for op in operands))
            case NotDefinition(operand=operand):
                return NotMatcher(self._build_operand(operand, target=target))
            case _:  # pragma: no cover - exhaustive (mypy proves it via assert_never)
                assert_never(condition_definition)
