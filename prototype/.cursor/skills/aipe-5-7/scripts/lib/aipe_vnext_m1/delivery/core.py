from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Sequence, Tuple

from aipe_vnext_m1.authorization.guards import AuthorizedEnvelopeGuard
from aipe_vnext_m1.contracts.validator import ContractValidator, ValidationResult
from aipe_vnext_m1.delivery.models import PatternMaturity, ResponsiveAcceptancePolicy
from aipe_vnext_m1.delivery.responsive import ResponsiveAcceptanceValidator
from aipe_vnext_m1.delivery.engineering_readiness import EngineeringDecisionReadinessValidator


@dataclass(frozen=True)
class StageDecision:
    status: str
    blockers: Tuple[str, ...] = ()
    deferred: Tuple[str, ...] = ()


class ProductConvergenceIntake:
    def __init__(self, validator: ContractValidator) -> None:
        self._validator = validator

    def validate(self, entry: Dict[str, Any]) -> ValidationResult:
        result = self._validator.validate("AIPE_PRODUCT_CONVERGENCE_ENTRY_V1_1", entry)
        findings = list(result.findings)
        if entry.get("entry_allowed") is not True:
            findings.append("PRODUCT_CONVERGENCE_ENTRY_NOT_ALLOWED")
        trace_kind = entry.get("trace_model", {}).get("kind")
        if trace_kind not in {"FEATURE", "REQUIREMENT", "CAPABILITY", "MIXED"}:
            findings.append("UNSUPPORTED_PRODUCT_TRACE_MODEL")
        return ValidationResult(not findings, findings)


class EngineeringReadinessEvaluator:
    HARD_BLOCKERS = frozenset({
        "SECURITY_BLOCKER",
        "AUTHORIZATION_MODEL_MISSING",
        "DATA_SCOPE_MODEL_MISSING",
        "HIGH_COST_ENGINEERING_DECISION",
        "MIGRATION_CONFLICT",
        "PRODUCT_CONFLICT",
    })

    def evaluate(self, findings: Iterable[Mapping[str, Any]]) -> StageDecision:
        blocking = []
        deferred = []
        for finding in findings:
            code = str(finding.get("code", "UNKNOWN_FINDING"))
            if code in self.HARD_BLOCKERS or finding.get("severity") == "BLOCKING":
                blocking.append(code)
            elif finding.get("deferrable", False):
                deferred.append(code)
        return StageDecision("BLOCKED" if blocking else "READY", tuple(blocking), tuple(deferred))

    def evaluate_baseline(self, baseline: Mapping[str, Any], *, frontend_applicable: bool = True,
                          backend_applicable: bool = True,
                          persistence_required: bool = True,
                          application_applicability: Mapping[str, Any] | None = None) -> StageDecision:
        result = EngineeringDecisionReadinessValidator().validate(
            baseline,
            frontend_applicable=frontend_applicable,
            backend_applicable=backend_applicable,
            persistence_required=persistence_required,
            application_applicability=application_applicability,
        )
        return StageDecision(
            "READY" if result.status == "READY" else "BLOCKED",
            result.blockers,
            result.deferred_implementation_decisions,
        )


class AuthorizedExecutionEnvelopeFactory:
    def __init__(self, validator: ContractValidator) -> None:
        self._validator = validator
        self._guard = AuthorizedEnvelopeGuard()

    def create(
        self,
        *,
        envelope_id: str,
        baseline_reference: str,
        baseline_hash: str,
        authorization_reference: str,
        execution_scope: Mapping[str, Sequence[str]],
        implementation_deltas: Sequence[str],
        engineering_deltas: Sequence[str],
        protected_baselines: Mapping[str, str],
    ) -> Dict[str, Any]:
        envelope = {
            "schema_version": "AIPE_AUTHORIZED_EXECUTION_ENVELOPE_V1",
            "envelope_id": envelope_id,
            "engineering_baseline": {"reference": baseline_reference, "hash": baseline_hash},
            "authorization": {"reference": authorization_reference, "status": "AUTHORIZED"},
            "execution_scope": {key: list(value) for key, value in execution_scope.items()},
            "allowed_deltas": {
                "implementation": list(implementation_deltas),
                "engineering_projection": list(engineering_deltas),
            },
            "protected_baselines": dict(protected_baselines),
            "boundaries": {
                "product": ["NO_PRODUCT_SCOPE_CHANGE"],
                "security": ["NO_SECURITY_BASELINE_WEAKENING"],
                "compliance": ["NO_COMPLIANCE_BYPASS"],
            },
            "escalation_conditions": [
                "PRODUCT_CHANGE_REQUIRED",
                "SECURITY_COMPLIANCE_BLOCKER",
                "AUTHORIZED_SCOPE_EXCEEDED",
            ],
            "completion_condition": "AUTHORIZED_SCOPE_VERIFIED_AND_EVIDENCE_COMPLETE",
        }
        validation = self._validator.validate("AIPE_AUTHORIZED_EXECUTION_ENVELOPE_V1", envelope)
        if not validation.valid:
            raise ValueError("INVALID_GENERATED_ENVELOPE:" + ";".join(validation.findings))
        guard = self._guard.validate(
            "AUTHORIZED_EXECUTION_ENVELOPE",
            envelope,
            expected_baseline_hash=baseline_hash,
            requested_scope=execution_scope,
            requested_deltas=tuple(implementation_deltas) + tuple(engineering_deltas),
        )
        if not guard.allowed:
            raise ValueError("GENERATED_ENVELOPE_REJECTED:" + guard.reason)
        return envelope


class PatternMaturityTracker:
    _ORDER = tuple(PatternMaturity)

    def advance(self, current: PatternMaturity, *, evidence_passed: bool) -> PatternMaturity:
        if not evidence_passed:
            return current
        index = self._ORDER.index(current)
        return self._ORDER[min(index + 1, len(self._ORDER) - 1)]


class VerificationEvidenceChain:
    REQUIRED = ("backend", "api_contract", "frontend", "integration", "security")

    def validate(self, evidence: Mapping[str, Any], *, prototype_alignment_required: bool | None = None,
                 applicability_decision: Mapping[str, Any] | None = None) -> StageDecision:
        required = list(self.REQUIRED)
        if applicability_decision is not None:
            derived = applicability_decision.get("applicability") == "REQUIRED"
            if prototype_alignment_required is not None and prototype_alignment_required != derived:
                return StageDecision("BLOCKED", ("APPLICATION_APPLICABILITY_AUTHORITY_CONFLICT",))
            prototype_alignment_required = derived
        if prototype_alignment_required:
            required.append("prototype_alignment")
        missing = tuple(name for name in required if evidence.get(name, {}).get("status") != "PASS")
        return StageDecision("BLOCKED" if missing else "PASS", missing)


class FullRegressionEvaluator:
    def evaluate(self, evidence: Mapping[str, Any]) -> StageDecision:
        required = ("command", "environment", "executed_count", "result", "evidence_reference")
        missing = tuple(key for key in required if evidence.get(key) in (None, "", 0))
        if missing:
            return StageDecision("BLOCKED", tuple(f"FULL_REGRESSION_MISSING:{key}" for key in missing))
        if evidence.get("result") != "PASS":
            return StageDecision("BLOCKED", ("FULL_REGRESSION_FAILED",))
        return StageDecision("PASS")

    def evaluate_responsive_alignment(
        self,
        *,
        current_page_count: int,
        policy: ResponsiveAcceptancePolicy,
        completed_required_checks: int,
    ) -> StageDecision:
        expected = ResponsiveAcceptanceValidator().required_check_count(current_page_count, policy)
        if completed_required_checks != expected:
            return StageDecision(
                "BLOCKED",
                (
                    "RESPONSIVE_REQUIRED_CHECK_COUNT_MISMATCH:"
                    f"expected={expected}:actual={completed_required_checks}",
                ),
            )
        return StageDecision("PASS")


class AsBuiltReconciler:
    FORBIDDEN = frozenset({"PRODUCT", "PERMISSION", "SECURITY", "COMPLIANCE"})

    def reconcile(self, deltas: Iterable[Mapping[str, Any]]) -> StageDecision:
        blockers = tuple(
            str(delta.get("delta_id", "UNKNOWN_DELTA"))
            for delta in deltas
            if str(delta.get("boundary", "ENGINEERING")) in self.FORBIDDEN
        )
        return StageDecision("BLOCKED" if blockers else "PASS", blockers)


class DeliveryHandoffBuilder:
    def build(self, *, release_id: str, artifact_refs: Sequence[str], evidence_refs: Sequence[str]) -> Dict[str, Any]:
        if not artifact_refs or not evidence_refs:
            raise ValueError("DELIVERY_HANDOFF_REFERENCES_REQUIRED")
        digest = hashlib.sha256("\n".join((*artifact_refs, *evidence_refs)).encode("utf-8")).hexdigest()
        return {
            "release_id": release_id,
            "artifact_refs": list(artifact_refs),
            "evidence_refs": list(evidence_refs),
            "manifest_hash": digest,
            "deployment_performed": False,
        }
