from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Tuple


BASELINE_REQUIRED_CHECKS: Tuple[str, ...] = (
    "type_static", "unit", "permission_negative", "data_scope", "state_rule", "integration",
    "concurrency", "build", "browser", "responsive", "prd_behavior_alignment", "prototype_alignment",
)


class BaselineValidationGuard:
    @staticmethod
    def validate(evidence: Mapping[str, Any]) -> Tuple[str, ...]:
        findings = [f"BASELINE_CHECK_NOT_PASS:{key}" for key in BASELINE_REQUIRED_CHECKS
                    if evidence.get(key) != "PASS"]
        construction = evidence.get("construction", {})
        if not isinstance(construction, Mapping) or construction.get("sufficient_for_functional_review") is not True:
            findings.append("CONSTRUCTION_NOT_SUFFICIENT")
        for key in ("blocking_product_gap", "blocking_engineering_gap"):
            if evidence.get(key) is not False:
                findings.append(f"BASELINE_BLOCKER_PRESENT:{key}")
        return tuple(findings)

    @classmethod
    def require_pass(cls, evidence: Mapping[str, Any]) -> None:
        findings = cls.validate(evidence)
        if findings:
            raise ValueError("BASELINE_VALIDATION_NOT_READY:" + ";".join(findings))


@dataclass(frozen=True)
class Candidate8ResumePlan:
    target_node: str
    replay_baseline_validation: bool
    repair_round: int
    historical_repair_scan_current: bool
    enhanced_security_decision: str


class Candidate8ResumePlanner:
    """Maps the accepted Candidate 7 baseline state into Candidate 8 without replay."""

    @staticmethod
    def assess(snapshot: Mapping[str, Any], *, candidate_hashes_unchanged: bool) -> Candidate8ResumePlan:
        if snapshot.get("current_node") != "DELIVERY_CONSTRUCTION":
            raise ValueError("CANDIDATE8_RESUME_SOURCE_NODE_MISMATCH")
        if snapshot.get("status") != "BASELINE_VALIDATION_PASS":
            raise ValueError("CANDIDATE8_RESUME_REQUIRES_BASELINE_VALIDATION_PASS")
        if not candidate_hashes_unchanged:
            raise ValueError("CANDIDATE8_RESUME_CANDIDATE_HASH_CHANGED")
        return Candidate8ResumePlan("DELIVERY_HUMAN_FUNCTIONAL_REVIEW", False,
                                    int(snapshot.get("repair_round", 0)), False, "NOT_YET_MADE")


class FinalRegressionGuard:
    @staticmethod
    def require_pass(evidence: Mapping[str, Any], *, security_requested: bool) -> None:
        required = list(BASELINE_REQUIRED_CHECKS) + ["functional_review"]
        if security_requested:
            required.extend(["security_regression", "enhanced_security_review"])
        failed = [key for key in required if evidence.get(key) != "PASS"]
        if failed:
            raise ValueError("FINAL_REGRESSION_NOT_READY:" + ",".join(failed))

    @staticmethod
    def security_fix_required_checks() -> Tuple[str, ...]:
        return ("targeted_finding_validation", "affected_feature_tests", "permission_security_negative",
                "integration", "relevant_concurrency_state", "security_retest", "final_full_regression")


def hg_d2_security_disclosure(*, decision: str, provider_status: str,
                              unresolved_blockers: Tuple[str, ...] = ()) -> Dict[str, Any]:
    return {"enhanced_security_decision": decision, "provider_status": provider_status,
            "unresolved_security_blockers": list(unresolved_blockers),
            "hg_d2_blocked": bool(unresolved_blockers)}
