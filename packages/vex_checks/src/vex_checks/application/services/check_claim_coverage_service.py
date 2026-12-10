"""Checks the claims of the VEX files against what backs them: the image premises, the code
rules."""

from collections.abc import Mapping, Sequence
from pathlib import PurePath

from vex_checks.application.ports.driven.code_rule_reader import CodeRuleReader
from vex_checks.application.ports.driven.vex_reader import VexReader
from vex_checks.application.ports.driving.check_claim_coverage_use_case import (
    CheckClaimCoverageUseCase,
    ClaimCoverageReport,
)
from vex_checks.domain.claims import evaluate_claim_coverage, merge_claims
from vex_checks.domain.descriptors import ImagePremise


class CheckClaimCoverageService(CheckClaimCoverageUseCase):
    """Over the registry's image premises and the code rules."""

    def __init__(
        self,
        *,
        premises: Mapping[str, ImagePremise],
        vex_paths: Sequence[PurePath],
        vex_reader: VexReader,
        code_rule_reader: CodeRuleReader,
    ) -> None:
        self._premises = premises
        self._vex_paths = vex_paths
        self._vex_reader = vex_reader
        self._code_rule_reader = code_rule_reader

    def check_claim_coverage(self) -> ClaimCoverageReport:
        justifications_by_advisory_id = merge_claims(
            self._vex_reader.read_claims(path) for path in self._vex_paths
        )
        problems = evaluate_claim_coverage(
            justifications_by_advisory_id,
            image_premise_ids=self._premises.keys(),
            code_rule_ids=self._code_rule_reader.read_code_rule_ids(),
        )
        return ClaimCoverageReport(problems=tuple(problems))
