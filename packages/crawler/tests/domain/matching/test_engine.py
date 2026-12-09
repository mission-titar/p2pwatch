import dataclasses
from pathlib import Path, PurePath

import pytest
import yaml

from p2pwatch.adapters.driven.config.matcher_config_schema import matcher_config_from_document
from p2pwatch.domain.matching.config import MatcherConfig, RegexDefinition
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.engine import (
    Explanation,
    MatchDecision,
    MatchingEngine,
    _first_matching_rule,
)
from p2pwatch.domain.matching.identifiers import TargetId
from p2pwatch.domain.matching.interpolation import InterpolationError
from p2pwatch.domain.matching.models import FileCandidate, TargetSegment
from p2pwatch.domain.matching.resolver import MatcherResolver, ResolvedTarget

_MAX_FILENAME_LENGTH = 4096
_MATCHER_FILE = PurePath("matcher.yml")


def test_explanation_is_frozen_and_holds_fields() -> None:
    explanation = Explanation(
        target_id=TargetId("062A"),
        rules_fired=("id_segment_exact", "keroro_large"),
        conditions_matched=("is_video", "keroro", "segment_id"),
        coverage_values=(("title_hit", 1.0),),
    )
    assert explanation.target_id == "062A"
    assert explanation.rules_fired == ("id_segment_exact", "keroro_large")
    assert explanation.conditions_matched == ("is_video", "keroro", "segment_id")
    assert explanation.coverage_values == (("title_hit", 1.0),)
    assert explanation.vetoes_fired == ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        explanation.target_id = TargetId("062B")  # type: ignore[misc]


def test_match_decision_is_frozen_and_holds_persisted_columns_plus_explanation() -> None:
    explanation = Explanation(
        target_id=TargetId("062A"),
        rules_fired=("id_segment_exact",),
        conditions_matched=("keroro",),
        coverage_values=(),
    )
    decision = MatchDecision(
        target_id=TargetId("062A"),
        rule_name="id_segment_exact",
        tier=DecisionTier.DOWNLOAD,
        explanation=explanation,
    )
    # The three columns that match_decisions will persist (spec §11).
    assert decision.target_id == "062A"
    assert decision.rule_name == "id_segment_exact"
    assert decision.tier is DecisionTier.DOWNLOAD
    assert decision.explanation is explanation
    with pytest.raises(dataclasses.FrozenInstanceError):
        decision.tier = DecisionTier.NOTIFY  # type: ignore[misc]


_TARGET_62A = TargetSegment(
    season=2,
    seasonal_number=11,
    absolute_number=62,
    letter="a",
    title="Les demoiselles cambrioleuses",
    status="found",
)

# Minimal config with two rules of distinct index to exercise "1st true" and "loop".
_TWO_RULE_RAW: dict[str, object] = {
    "conditions": {
        "is_video": {"regex": r"\.(avi|mkv)$"},
        "seg": {"regex": r"n[°o]?\s*0*{absolute_number}\s*{letter}"},
        "keroro": {"keyword": "keroro"},
    },
    "rules": [
        {"name": "exact", "tier": "download", "scope": "unattributed", "all": ["is_video", "seg"]},
        {"name": "large", "tier": "catalog", "scope": "unattributed", "any": ["keroro"]},
    ],
}


def _resolve(
    raw: dict[str, object], *, target: TargetSegment
) -> tuple[MatcherConfig, ResolvedTarget]:
    config = matcher_config_from_document(raw, file_path=_MATCHER_FILE)
    resolved = MatcherResolver(config).resolve_target(target)
    return config, resolved


def test_first_matching_rule_returns_index_zero_when_first_rule_true() -> None:
    config, resolved = _resolve(_TWO_RULE_RAW, target=_TARGET_62A)
    candidate = FileCandidate(filename="Keroro N°062A.avi")
    assert _first_matching_rule(config, resolved=resolved, candidate=candidate) == (
        0,
        "exact",
        "download",
    )


def test_first_matching_rule_skips_to_later_rule_when_first_false() -> None:
    config, resolved = _resolve(_TWO_RULE_RAW, target=_TARGET_62A)
    # Not video + no 062A segment -> "exact" false; "keroro" true -> 2nd rule.
    candidate = FileCandidate(filename="keroro autre chose.txt")
    assert _first_matching_rule(config, resolved=resolved, candidate=candidate) == (
        1,
        "large",
        "catalog",
    )


def test_first_matching_rule_returns_none_when_no_rule_true() -> None:
    config, resolved = _resolve(_TWO_RULE_RAW, target=_TARGET_62A)
    candidate = FileCandidate(filename="naruto 062.txt")
    assert _first_matching_rule(config, resolved=resolved, candidate=candidate) is None


# --- Canonical config §8.3 (reused by several tests) ---
# Single source of truth: the deployment matcher config (operator-editable), not an inline
# copy. So these tests validate the policy actually shipped. Cf. test_golden_corpus.
_CANONICAL_MATCHER = Path(__file__).resolve().parents[5] / "deploy" / "matcher.yml"
_CANONICAL_RAW: dict[str, object] = yaml.safe_load(_CANONICAL_MATCHER.read_text(encoding="utf-8"))

_TARGET_62B = TargetSegment(
    season=2,
    seasonal_number=11,
    absolute_number=62,
    letter="b",
    title="Le grand combat sous-marin",
    status="lost",
)

_REAL_62A_FILENAME = (
    "[TV] KERORO MISSION TITAR N°062A « Les demoiselles cambrioleuses » "
    "[Dimanche 21 septembre 2008 à 16H50 sur TELETOON].avi"
)


def _canonical_engine() -> MatchingEngine:
    config = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    return MatchingEngine(
        config, targets=(_TARGET_62A, _TARGET_62B), max_filename_length=_MAX_FILENAME_LENGTH
    )


def test_evaluate_real_62a_is_download_via_first_rule_on_62a() -> None:
    decisions = _canonical_engine().evaluate_file((FileCandidate(filename=_REAL_62A_FILENAME),))
    assert len(decisions) == 1
    assert decisions[0].tier is DecisionTier.DOWNLOAD
    assert decisions[0].rule_name == "id_segment_exact"
    assert decisions[0].target_id == "062A"


def test_evaluate_discards_non_keroro_file() -> None:
    decisions = _canonical_engine().evaluate_file(
        (FileCandidate(filename="Naruto épisode 062 VF.avi"),)
    )
    assert decisions == []


def test_evaluate_returns_empty_list_not_none_for_discard() -> None:
    # The discard sentinel is now [] (a list), never None (spec §4).
    decisions = _canonical_engine().evaluate_file(
        (FileCandidate(filename="totally unrelated.txt"),)
    )
    assert decisions == []
    assert isinstance(decisions, list)


def test_evaluate_highest_tier_comes_from_a_different_target() -> None:
    # "keroro N°062B.avi": 62A -> catalog (keroro_large, not attributable); 62B -> download
    # (id_segment_exact). Only 62B is attributable -> the sole emitted decision is 62B.
    decisions = _canonical_engine().evaluate_file((FileCandidate(filename="keroro N°062B.avi"),))
    assert len(decisions) == 1
    assert decisions[0].tier is DecisionTier.DOWNLOAD
    assert decisions[0].rule_name == "id_segment_exact"
    assert decisions[0].target_id == "062B"


def test_evaluate_notify_tier_via_title_review() -> None:
    # Close title, NO source marker -> title_review (notify, segment-level) on 062A only.
    candidate = FileCandidate(filename="KERORO Les demoiselles cambrioleuses.avi")
    decisions = _canonical_engine().evaluate_file((candidate,))
    assert len(decisions) == 1
    assert decisions[0].tier is DecisionTier.NOTIFY
    assert decisions[0].rule_name == "title_review"
    assert decisions[0].target_id == "062A"


def test_evaluate_tiebreak_same_tier_lowest_target_id_wins() -> None:
    # "Keroro" filler only -> 62A and 62B BOTH give keroro_large (catalog, not attributable)
    # -> single-winner fallback -> tie-break by target_id: 062A < 062B.
    decisions = _canonical_engine().evaluate_file(
        (FileCandidate(filename="Keroro rediffusion.mkv"),)
    )
    assert len(decisions) == 1
    assert decisions[0].tier is DecisionTier.CATALOG
    assert decisions[0].rule_name == "keroro_large"
    assert decisions[0].target_id == "062A"


# --- Tie-break by rule INDEX (isolated from target_id) ---
# Two download rules; the target with the LARGER target_id matches the rule with the
# SMALLER index. If only target_id broke ties, the wrong target would win; index must prevail.
_INDEX_TIEBREAK_RAW: dict[str, object] = {
    "conditions": {
        "is_video": {"regex": r"\.(avi|mkv)$"},
        "seg": {"regex": r"n[°o]?\s*0*{absolute_number}\s*{letter}"},
        "title_hit": {"coverage": "title", "min_coverage": 0.6},
    },
    "rules": [
        {
            "name": "by_segment",
            "tier": "download",
            "scope": "unattributed",
            "all": ["is_video", "seg"],
        },
        {
            "name": "by_title",
            "tier": "download",
            "scope": "unattributed",
            "all": ["is_video", {"condition": "title_hit", "min_coverage": 0.6}],
        },
    ],
}


def test_evaluate_tiebreak_same_tier_lowest_rule_index_wins_over_target_id() -> None:
    config = matcher_config_from_document(_INDEX_TIEBREAK_RAW, file_path=_MATCHER_FILE)
    # target_high: large target_id (099Z), matches by_segment (index 0).
    target_high = TargetSegment(
        season=2, seasonal_number=99, absolute_number=99, letter="z", title="zzz unrelated"
    )
    # target_low: small target_id (001A), matches by_title (index 1).
    target_low = TargetSegment(
        season=2,
        seasonal_number=1,
        absolute_number=1,
        letter="a",
        title="Les demoiselles cambrioleuses",
    )
    engine = MatchingEngine(
        config, targets=(target_low, target_high), max_filename_length=_MAX_FILENAME_LENGTH
    )
    candidate = FileCandidate(filename="N°099Z Les demoiselles cambrioleuses.avi")
    # by_segment / by_title are NOT attributable rule names -> single-winner fallback.
    # Index 0 (by_segment on 099Z) prevails over index 1 (by_title on 001A), DESPITE
    # 001A < 099Z: the rule index breaks the tie BEFORE the target_id.
    decisions = engine.evaluate_file((candidate,))
    assert len(decisions) == 1
    assert decisions[0].rule_name == "by_segment"
    assert decisions[0].target_id == "099Z"


def test_evaluate_rejects_filename_over_max_length() -> None:
    config = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    engine = MatchingEngine(config, targets=(_TARGET_62A,), max_filename_length=16)
    assert engine.evaluate_file((FileCandidate(filename="Keroro N°062A.avi"),)) == []


def test_evaluate_accepts_filename_at_or_below_max_length() -> None:
    config = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    engine = MatchingEngine(config, targets=(_TARGET_62A,), max_filename_length=4096)
    decisions = engine.evaluate_file((FileCandidate(filename="Keroro N°062A.avi"),))
    assert len(decisions) == 1
    assert decisions[0].tier is DecisionTier.DOWNLOAD


def test_engine_resolves_each_target_once_at_construction() -> None:
    # A pattern no target fills, which validation would refuse, fails each target's resolution.
    config = MatcherConfig(conditions={"unfilled": RegexDefinition(pattern="{bogus}")})
    with pytest.raises(InterpolationError, match="bogus"):
        MatchingEngine(config, targets=(_TARGET_62A,), max_filename_length=_MAX_FILENAME_LENGTH)
    engine = MatchingEngine(config, targets=(), max_filename_length=_MAX_FILENAME_LENGTH)
    assert engine.target(_TARGET_62A.target_id) is None


def test_evaluate_explanation_lists_coverage_value_even_below_threshold() -> None:
    decisions = _canonical_engine().evaluate_file(
        (FileCandidate(filename="keroro rediffusion.mkv"),)
    )
    assert len(decisions) == 1
    coverage_names = [name for name, _ in decisions[0].explanation.coverage_values]
    assert "title_hit" in coverage_names
    assert "title_hit" not in decisions[0].explanation.conditions_matched


def test_explanation_on_real_62a_lists_fired_rules_conditions_and_coverage() -> None:
    decisions = _canonical_engine().evaluate_file((FileCandidate(filename=_REAL_62A_FILENAME),))
    assert len(decisions) == 1
    explanation = decisions[0].explanation
    assert explanation.target_id == "062A"
    # The real 62A fires on 4 rules. segment_id_loose does not fire (the trailing letter of
    # "062A" fails its digit boundary), so numero_nu_confirmed / numero_nu are absent;
    # archive_candidate is absent (no archive).
    assert explanation.rules_fired == (
        "id_segment_exact",
        "title_confirmed",
        "id_episode_explicit",
        "title_review",
        "keroro_large",
    )
    assert "title_hit" in explanation.conditions_matched
    assert "keroro" in explanation.conditions_matched
    assert "segment_id" in explanation.conditions_matched
    assert explanation.conditions_matched == tuple(sorted(explanation.conditions_matched))
    assert explanation.coverage_values == (("title_hit", 1.0),)


def test_explanation_single_rule_fired_and_no_coverage_condition() -> None:
    raw: dict[str, object] = {
        "conditions": {
            "is_video": {"regex": r"\.(avi|mkv)$"},
            "seg": {"regex": r"n[°o]?\s*0*{absolute_number}\s*{letter}"},
        },
        "rules": [
            {
                "name": "only",
                "tier": "download",
                "scope": "unattributed",
                "all": ["is_video", "seg"],
            }
        ],
    }
    engine = MatchingEngine(
        matcher_config_from_document(raw, file_path=_MATCHER_FILE),
        targets=(_TARGET_62A,),
        max_filename_length=_MAX_FILENAME_LENGTH,
    )
    decisions = engine.evaluate_file((FileCandidate(filename="N°062A.avi"),))
    assert len(decisions) == 1
    assert decisions[0].explanation.rules_fired == ("only",)
    assert decisions[0].explanation.coverage_values == ()
    assert decisions[0].explanation.conditions_matched == ("is_video", "seg")


# --- Multi-target fan-out (spec §3/§4/§11) ------------------------------------------------
_TARGET_94A = TargetSegment(
    season=2,
    seasonal_number=43,
    absolute_number=94,
    letter="a",
    title="La Terre est à nous !",
)


def _fanout_engine() -> MatchingEngine:
    # Canonical prod policy over a bi-segment episode (62A/62B) plus a mono episode (94A):
    # enough to exercise every §3/§11 fan-out branch against the shipped matcher.yml.
    config = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    return MatchingEngine(
        config,
        targets=(_TARGET_62A, _TARGET_62B, _TARGET_94A),
        max_filename_length=_MAX_FILENAME_LENGTH,
    )


def _triples(decisions: list[MatchDecision]) -> list[tuple[str, str, str]]:
    return [(d.target_id, d.tier, d.rule_name) for d in decisions]


def test_evaluate_bare_number_fans_out_to_both_segments() -> None:
    # §11 clean bare number: no segment-level signal -> both segments emitted (rule 2).
    decisions = _fanout_engine().evaluate_file((FileCandidate(filename="Keroro 62.avi"),))
    assert _triples(decisions) == [
        ("062A", "notify", "numero_nu"),
        ("062B", "notify", "numero_nu"),
    ]


def test_evaluate_title_a_plus_bare_number_pins_segment_a_only() -> None:
    # §11 title A + bare number: the segment-level title cuts the fan-out (rule 1) -> A only.
    decisions = _fanout_engine().evaluate_file(
        (FileCandidate(filename="Keroro 62 Les demoiselles cambrioleuses.avi"),)
    )
    assert _triples(decisions) == [("062A", "notify", "title_review")]


def test_evaluate_both_segment_titles_emit_both_segments() -> None:
    # §11 both titles present: each title pins its own segment (rule 1) -> both emitted.
    decisions = _fanout_engine().evaluate_file(
        (
            FileCandidate(
                filename="Keroro Les demoiselles cambrioleuses Le grand combat sous-marin.avi"
            ),
        )
    )
    assert _triples(decisions) == [
        ("062A", "notify", "title_review"),
        ("062B", "notify", "title_review"),
    ]


def test_evaluate_bare_number_with_source_marker_fans_out_to_download() -> None:
    # §3 row 3: bare number + source marker -> both segments in download (no tier cap).
    decisions = _fanout_engine().evaluate_file((FileCandidate(filename="Keroro 62 teletoon.avi"),))
    assert _triples(decisions) == [
        ("062A", "download", "numero_nu_confirmed"),
        ("062B", "download", "numero_nu_confirmed"),
    ]


def test_evaluate_mono_episode_bare_number_emits_single_segment() -> None:
    # §11 mono episode: a single-segment episode fans out to exactly one segment.
    decisions = _fanout_engine().evaluate_file((FileCandidate(filename="Keroro 94.avi"),))
    assert _triples(decisions) == [("094A", "notify", "numero_nu")]


def test_evaluate_out_of_range_bare_number_is_evicted() -> None:
    # §11 out of range: a bare number beyond the last target reaches keroro_large, whose
    # { not: episode_number } guard vetoes it (Approach 1 eviction) -> discarded, no catalog
    # fallback. Seasonal SxE / NNxNN forms without a letter are NOT bare numbers and still
    # fall back to catalog (see the golden corpus).
    decisions = _fanout_engine().evaluate_file((FileCandidate(filename="Keroro 130.avi"),))
    assert decisions == []


def test_evaluate_lettered_segment_pins_that_segment_only() -> None:
    # §3 row 4: a lettered number (N°062A) is segment-level -> only that segment (rule 1).
    decisions = _fanout_engine().evaluate_file((FileCandidate(filename="Keroro N°062A.avi"),))
    assert _triples(decisions) == [("062A", "download", "id_segment_exact")]


# --- evaluate_file: one file known under several names (spec amuleapi-migration §8.4) ---


def _union(*names: str) -> list[tuple[str, str, str]]:
    engine = _fanout_engine()
    forward = engine.evaluate_file([FileCandidate(filename=name) for name in names])
    backward = engine.evaluate_file([FileCandidate(filename=name) for name in reversed(names)])
    assert _triples(forward) == _triples(backward)
    return _triples(forward)


def test_evaluate_all_same_target_keeps_the_highest_tier_whatever_the_name_order() -> None:
    # title_review (notify) and title_confirmed (download) both on 062A: download wins.
    assert _union(
        "Keroro Les demoiselles cambrioleuses.avi",
        "Keroro Les demoiselles cambrioleuses teletoon.avi",
    ) == [("062A", "download", "title_confirmed")]


def test_evaluate_all_same_target_same_tier_keeps_the_smallest_rule_index() -> None:
    # id_segment_exact (index 0) and title_confirmed (index 1), both download on 062A.
    assert _union("Keroro Les demoiselles cambrioleuses teletoon.avi", "Keroro N°062A.avi") == [
        ("062A", "download", "id_segment_exact")
    ]


def test_evaluate_all_attribution_from_one_name_drops_another_names_catch_all() -> None:
    # "Keroro rediffusion.mkv" alone is catch-all 062A; the other name attributes 062B.
    assert _union("Keroro N°062B.avi", "Keroro rediffusion.mkv") == [
        ("062B", "download", "id_segment_exact")
    ]


def test_evaluate_all_without_attribution_yields_one_catch_all_winner() -> None:
    assert _union("Keroro rediffusion.mkv", "random.txt") == [("062A", "catalog", "keroro_large")]


def test_evaluate_all_segment_signal_of_one_name_cuts_the_fan_out_of_another() -> None:
    # Same per-episode rule as a single name: a segment-level signal pins that segment only.
    assert _union("Keroro 62.avi", "Keroro Les demoiselles cambrioleuses.avi") == [
        ("062A", "notify", "title_review")
    ]


def test_evaluate_all_skips_an_over_long_name_but_keeps_the_others() -> None:
    config = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    engine = MatchingEngine(config, targets=(_TARGET_62A,), max_filename_length=20)
    decisions = engine.evaluate_file(
        [FileCandidate(filename="Keroro N°062A.avi"), FileCandidate(filename="x" * 21)]
    )
    assert _triples(decisions) == [("062A", "download", "id_segment_exact")]


def test_evaluate_all_explains_with_the_winning_name() -> None:
    winner = FileCandidate(filename="Keroro N°062A.avi")
    decisions = _fanout_engine().evaluate_file(
        [FileCandidate(filename="Keroro rediffusion.mkv"), winner]
    )
    assert decisions[0].explanation == _fanout_engine().explain(
        [winner], target_id=TargetId("062A")
    )


def test_evaluate_all_of_no_name_is_a_discard() -> None:
    assert _fanout_engine().evaluate_file([]) == []


# --- The rule's scope drives the fan-out, whatever the rule is called ---
_SCOPE_RAW: dict[str, object] = {
    "conditions": {
        "is_video": {"regex": r"\.(avi|mkv)$"},
        "lettered": {"regex": r"n°0*{absolute_number}{letter}"},
        "bare": {"regex": r"\b0*{absolute_number}\b"},
        "keroro": {"keyword": "keroro"},
    },
    "rules": [
        {"name": "pin", "tier": "notify", "scope": "segment", "all": ["is_video", "lettered"]},
        {"name": "whole", "tier": "download", "scope": "episode", "all": ["is_video", "bare"]},
        {"name": "fallback", "tier": "catalog", "scope": "unattributed", "any": ["keroro"]},
    ],
}


def _scope_triples(filename: str) -> list[tuple[str, str, str]]:
    engine = MatchingEngine(
        matcher_config_from_document(_SCOPE_RAW, file_path=_MATCHER_FILE),
        targets=(_TARGET_62A, _TARGET_62B),
        max_filename_length=_MAX_FILENAME_LENGTH,
    )
    return _triples(engine.evaluate_file((FileCandidate(filename=filename),)))


def test_episode_scope_fans_out_to_every_segment() -> None:
    assert _scope_triples("keroro 62.avi") == [
        ("062A", "download", "whole"),
        ("062B", "download", "whole"),
    ]


def test_segment_scope_pins_one_segment_and_cuts_the_episode_fan_out() -> None:
    # The weaker segment-scoped rule wins over the episode one: a single winner would not.
    assert _scope_triples("keroro 62 n°062b.avi") == [("062B", "notify", "pin")]


def test_segment_scope_emits_every_pinned_segment() -> None:
    assert _scope_triples("keroro n°062a n°062b.avi") == [
        ("062A", "notify", "pin"),
        ("062B", "notify", "pin"),
    ]


def test_unattributed_scope_yields_a_single_winner() -> None:
    assert _scope_triples("keroro.avi") == [("062A", "catalog", "fallback")]


# --- Vetoes: one name is enough to exclude a target for the whole file ---
_VETO_RAW: dict[str, object] = {
    "conditions": {
        "keroro": {"keyword": "keroro"},
        "foreign": {"regex": r"\bITA\b"},
        "marked": {"regex": r"n°\d"},
        "mine": {"regex": r"n°0*{absolute_number}(?!\d)"},
        "other": {"all": ["marked", {"not": "mine"}]},
    },
    "vetoes": ["foreign", "other"],
    # Episode scope fans out to every surviving target, which makes the vetoes visible.
    "rules": [{"name": "any", "tier": "catalog", "scope": "episode", "any": ["keroro"]}],
}


def _veto_targets(*names: str, max_filename_length: int = 4096) -> list[str]:
    engine = MatchingEngine(
        matcher_config_from_document(_VETO_RAW, file_path=_MATCHER_FILE),
        targets=(_TARGET_62A, _TARGET_62B, _TARGET_94A),
        max_filename_length=max_filename_length,
    )
    decisions = engine.evaluate_file([FileCandidate(filename=name) for name in names])
    return [d.target_id for d in decisions]


def test_no_veto_keeps_every_target() -> None:
    assert _veto_targets("keroro.avi") == ["062A", "062B", "094A"]


def test_a_veto_on_one_name_is_not_defeated_by_a_clean_alias() -> None:
    assert _veto_targets("keroro ITA.avi", "keroro.avi") == []
    assert _veto_targets("keroro.avi", "keroro ITA.avi") == []


def test_a_per_target_veto_excludes_only_the_other_targets() -> None:
    assert _veto_targets("keroro n°094.avi") == ["094A"]
    assert _veto_targets("keroro.avi", "keroro n°062.avi") == ["062A", "062B"]


def test_an_over_long_name_cannot_veto() -> None:
    assert _veto_targets("keroro.avi", "keroro ITA" + "x" * 30, max_filename_length=20) == [
        "062A",
        "062B",
        "094A",
    ]
