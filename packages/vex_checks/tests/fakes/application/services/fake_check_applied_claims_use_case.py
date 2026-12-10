from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePath

from vex_checks.application.ports.driving.check_applied_claims_use_case import (
    AppliedClaimsReport,
    CheckAppliedClaimsUseCase,
)
from vex_checks.domain.broken_input_error import BrokenInputError
from vex_checks.domain.claim_problem import ClaimProblem


@dataclass(kw_only=True, frozen=True)
class AppliedClaimsCheck:
    sbom_path: PurePath
    vex_path: PurePath
    sarif_path: PurePath | None


class FakeCheckAppliedClaimsUseCase(CheckAppliedClaimsUseCase):
    """Records each check it is asked for, and answers the same report to each, or raises
    ``broken_input_error`` when given one."""

    def __init__(
        self,
        problems: Sequence[ClaimProblem] = (),
        *,
        vex_location: str = "",
        broken_input_error: BrokenInputError | None = None,
    ) -> None:
        self._problems = tuple(problems)
        self._vex_location = vex_location
        self._broken_input_error = broken_input_error
        self.checks: list[AppliedClaimsCheck] = []

    def check_applied_claims(
        self, sbom_path: PurePath, *, vex_path: PurePath, sarif_path: PurePath | None
    ) -> AppliedClaimsReport:
        self.checks.append(
            AppliedClaimsCheck(sbom_path=sbom_path, vex_path=vex_path, sarif_path=sarif_path)
        )
        if self._broken_input_error is not None:
            raise self._broken_input_error
        return AppliedClaimsReport(problems=self._problems, vex_location=self._vex_location)
