from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import (
    DecisionRecord,
    Explanation,
    MatchDecision,
    to_record,
)
from p2pwatch.domain.matching.identifiers import TargetId


def _decision(tier: DecisionTier = DecisionTier.DOWNLOAD) -> MatchDecision:
    return MatchDecision(
        target_id=TargetId("062A"),
        rule_name="id_segment_exact",
        tier=tier,
        explanation=Explanation(
            target_id=TargetId("062A"),
            rules_fired=("id_segment_exact",),
            conditions_matched=(),
            coverage_values=(),
        ),
    )


def test_to_record_projects_the_three_comparable_fields() -> None:
    record = to_record(_decision())
    assert record == DecisionRecord(
        target_id=TargetId("062A"), rule_name="id_segment_exact", tier=DecisionTier.DOWNLOAD
    )


def test_decision_record_is_frozen_and_equal_by_value() -> None:
    a = DecisionRecord(target_id=TargetId("062A"), rule_name="r", tier=DecisionTier.CATALOG)
    b = DecisionRecord(target_id=TargetId("062A"), rule_name="r", tier=DecisionTier.CATALOG)
    assert a == b
    assert hash(a) == hash(b)


def test_records_differ_when_any_field_differs() -> None:
    base = to_record(_decision(tier=DecisionTier.DOWNLOAD))
    assert base != to_record(_decision(tier=DecisionTier.NOTIFY))
