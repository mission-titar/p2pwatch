import random
from pathlib import PurePath

from p2pwatch.adapters.driven.config.matcher_config_schema import matcher_config_from_document
from p2pwatch.domain.matching.engine import MatchDecision, MatchingEngine
from p2pwatch.domain.matching.models import FileCandidate, TargetSegment

_MAX_FILENAME_LENGTH = 4096
_MATCHER_FILE = PurePath("matcher.yml")

# CONSTANT seed: every run is identical (zero flakiness, cf. spec §16).
_SEED = 20260610

_CANONICAL_RAW: dict[str, object] = {
    "conditions": {
        "keroro": {"keyword": "keroro"},
        "titar": {"keyword": "titar"},
        "keroro_titar": {"any": ["keroro", "titar"]},
        "teletoon": {"regex": "t[eé]l[eé]toon"},
        "segment_id": {"regex": r"n[°o]?\s*0*{absolute_number}\s*{letter}"},
        "foreign_lang": {
            "regex": (
                r"\b(ITA|KOR|Korean|Italiano|Coreano|VOSTFR|VOSTA|Subs?FR|"
                r"Espa[nñ]ol|English\s?Dub|ENG)\b"
            ),
        },
        "title_hit": {"coverage": "title", "min_coverage": 0.6},
        "is_video": {"regex": r"\.(avi|mkv|mp4|mpg|ogm)$"},
    },
    "vetoes": ["foreign_lang"],
    "rules": [
        {
            "name": "id_segment_exact",
            "tier": "download",
            "scope": "segment",
            "all": ["is_video", "segment_id", "keroro"],
        },
        {
            "name": "teletoon_titre",
            "tier": "download",
            "scope": "segment",
            "all": ["teletoon", {"condition": "title_hit", "min_coverage": 0.6}],
        },
        {
            "name": "numero_titre",
            "tier": "notify",
            "scope": "segment",
            "all": ["segment_id", {"condition": "title_hit", "min_coverage": 0.5}],
        },
        {
            "name": "keroro_large",
            "tier": "catalog",
            "scope": "unattributed",
            "all": ["keroro_titar"],
        },
    ],
}


def _targets() -> list[TargetSegment]:
    return [
        TargetSegment(
            season=2,
            seasonal_number=11,
            absolute_number=62,
            letter="a",
            title="Les demoiselles cambrioleuses",
            status="found",
        ),
        TargetSegment(
            season=2,
            seasonal_number=11,
            absolute_number=62,
            letter="b",
            title="Le grand combat sous-marin",
            status="lost",
        ),
        TargetSegment(
            season=1,
            seasonal_number=5,
            absolute_number=5,
            letter="a",
            title="Un titre quelconque",
            status="lost",
        ),
    ]


_FILENAMES = [
    "[TV] KERORO MISSION TITAR N°062A « Les demoiselles cambrioleuses »"
    " [21 septembre 2008 TELETOON].avi",
    "KERORO N°062A Les demoiselles cambrioleuses.txt",
    "Keroro Gunso opening.mkv",
    "Naruto épisode 062 VF.avi",
    "keroro mission titar 062b grand combat.avi",
    "Keroro N°062A Les demoiselles cambrioleuses ITA.avi",
]


def test_property_decision_invariant_under_target_reordering() -> None:
    # P1: reordering targets NEVER changes the decision (§8.5 determinism).
    config = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    rng = random.Random(_SEED)
    base_targets = _targets()
    reference_engine = MatchingEngine(
        config, targets=base_targets, max_filename_length=_MAX_FILENAME_LENGTH
    )
    for filename in _FILENAMES:
        candidate = FileCandidate(filename=filename)
        expected = reference_engine.evaluate_file((candidate,))
        for _ in range(20):  # 20 seeded permutations per file (deterministic)
            shuffled = base_targets[:]
            rng.shuffle(shuffled)
            got = MatchingEngine(
                config, targets=shuffled, max_filename_length=_MAX_FILENAME_LENGTH
            ).evaluate_file((candidate,))
            assert got == expected, f"decision depends on target order for {filename!r}"


def _max_tier(decisions: list[MatchDecision]) -> int | None:
    return max((d.tier.rank for d in decisions), default=None)


def test_property_higher_priority_rule_never_lowers_tier() -> None:
    # P2: prepending a higher-priority rule never lowers the strongest resulting tier (§16).
    config_base = matcher_config_from_document(_CANONICAL_RAW, file_path=_MATCHER_FILE)
    raw_boosted = {
        "conditions": dict(_CANONICAL_RAW["conditions"]),  # type: ignore[call-overload]
        "vetoes": _CANONICAL_RAW["vetoes"],
        "rules": [
            {
                "name": "boost_keroro_download",
                "tier": "download",
                "scope": "unattributed",
                "any": ["keroro_titar"],
            },
            *_CANONICAL_RAW["rules"],  # type: ignore[misc]
        ],
    }
    config_boosted = matcher_config_from_document(raw_boosted, file_path=_MATCHER_FILE)
    targets = _targets()
    engine_base = MatchingEngine(
        config_base, targets=targets, max_filename_length=_MAX_FILENAME_LENGTH
    )
    engine_boosted = MatchingEngine(
        config_boosted, targets=targets, max_filename_length=_MAX_FILENAME_LENGTH
    )
    for filename in _FILENAMES:
        candidate = FileCandidate(filename=filename)
        base_tier = _max_tier(engine_base.evaluate_file((candidate,)))
        if base_tier is None:
            continue  # a discarded file may stay discarded
        boosted_tier = _max_tier(engine_boosted.evaluate_file((candidate,)))
        assert boosted_tier is not None, f"{filename!r}: decided without boost, discarded with it?!"
        assert boosted_tier >= base_tier, f"{filename!r}: a higher-priority rule LOWERED the tier"
