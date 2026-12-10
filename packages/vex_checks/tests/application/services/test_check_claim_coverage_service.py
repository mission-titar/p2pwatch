"""CheckClaimCoverageService: the claims of every VEX, the registry's image premises and the code
rules, read and handed to their bijection."""

from pathlib import PurePath

from tests.fakes.adapters.driven.fake_code_rule_reader import FakeCodeRuleReader
from tests.fakes.adapters.driven.fake_vex_reader import FakeVexReader
from vex_checks.application.services.check_claim_coverage_service import CheckClaimCoverageService
from vex_checks.domain.claim_problem import ClaimProblem
from vex_checks.domain.descriptors import DpkgPackageAbsent

CRAWLER_VEX = PurePath("/repo/security/crawler.vex.openvex.json")
AMULE_VEX = PurePath("/repo/security/amule.vex.openvex.json")
NOT_PRESENT = "vulnerable_code_not_present"
NOT_IN_EXECUTE_PATH = "vulnerable_code_not_in_execute_path"


def test_claims_each_backed_by_its_image_premise_or_code_rule_are_no_problem() -> None:
    check_claim_coverage_service = CheckClaimCoverageService(
        premises={"CVE-IMAGE": DpkgPackageAbsent(package="nghttp2")},
        vex_paths=(CRAWLER_VEX,),
        vex_reader=FakeVexReader({"CVE-IMAGE": NOT_PRESENT, "CVE-SOURCE": NOT_IN_EXECUTE_PATH}),
        code_rule_reader=FakeCodeRuleReader({"CVE-SOURCE"}),
    )

    assert check_claim_coverage_service.check_claim_coverage().problems == ()


def test_the_image_premises_and_the_code_rules_are_checked_against_the_claims() -> None:
    check_claim_coverage_service = CheckClaimCoverageService(
        premises={"CVE-IMAGE": DpkgPackageAbsent(package="nghttp2")},
        vex_paths=(CRAWLER_VEX,),
        vex_reader=FakeVexReader({}),
        code_rule_reader=FakeCodeRuleReader({"CVE-SOURCE"}),
    )

    assert check_claim_coverage_service.check_claim_coverage().problems == (
        ClaimProblem(advisory_id="CVE-IMAGE", message="premise has no claim"),
        ClaimProblem(advisory_id="CVE-SOURCE", message="code rule has no claim"),
    )


def test_the_claims_of_every_vex_are_checked() -> None:
    check_claim_coverage_service = CheckClaimCoverageService(
        premises={"CVE-IMAGE": DpkgPackageAbsent(package="nghttp2")},
        vex_paths=(CRAWLER_VEX, AMULE_VEX),
        vex_reader=FakeVexReader(
            {},
            claims_by_vex_path={
                CRAWLER_VEX: {"CVE-SOURCE": NOT_IN_EXECUTE_PATH},
                AMULE_VEX: {"CVE-IMAGE": NOT_PRESENT, "CVE-UNBACKED": NOT_PRESENT},
            },
        ),
        code_rule_reader=FakeCodeRuleReader({"CVE-SOURCE"}),
    )

    assert check_claim_coverage_service.check_claim_coverage().problems == (
        ClaimProblem(advisory_id="CVE-UNBACKED", message="claim has no premise or code rule"),
    )
