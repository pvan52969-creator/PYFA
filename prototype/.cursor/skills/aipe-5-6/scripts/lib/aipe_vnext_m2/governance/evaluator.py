"""Read-only deterministic evaluator for R2 hard governance."""

from __future__ import annotations

import copy
from typing import Any, Iterable, Mapping, NamedTuple

from aipe_vnext_m2.product.contracts import validate_candidate_artifact, validate_delta
from aipe_vnext_m2.product.errors import CandidateError

from .contracts import (
    GuardrailContractError,
    GuardrailDecision,
    GuardrailEvaluation,
    GuardrailFinding,
    GuardrailResponsibility,
    ResponsibilityEvaluation,
    validate_authority_evaluation_binding,
    validate_authority_snapshot,
    validate_authority_view,
)
from .coverage import coverage_evidence, derive_hard_claims, producer_claim_hints
from .policy import resolve_guardrail_policy
from .registry import GuardrailDefinition, GuardrailRegistry, default_registry
from .repository_binding import (
    TrustedRepositoryBinding,
    validate_trusted_repository_binding,
)


_PRIORITY = {
    GuardrailDecision.PASS: 0,
    GuardrailDecision.BLOCK: 1,
    GuardrailDecision.REQUIRES_DECISION: 2,
    GuardrailDecision.CONFLICT: 3,
}
_EXECUTION_AVAILABLE = {"IMPLEMENTATION_AVAILABLE", "EXTERNAL_AUTHORIZED_AVAILABLE"}
_PRODUCT_CAPABILITY = {"ESTABLISHED", "PLANNED", "EXTERNAL_AUTHORIZED"}


class _GuardrailRuntimeContext(NamedTuple):
    repository_binding: TrustedRepositoryBinding | None


class GuardrailEvaluator:
    """Evaluates declared hard claims without synthesizing or repairing Product content."""

    __slots__ = (
        "registry",
        "policy_identity",
        "policy_version",
        "policy_hash",
        "_runtime_context",
    )

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "_runtime_context" and hasattr(self, "_runtime_context"):
            raise AttributeError("Evaluator runtime context is immutable")
        object.__setattr__(self, name, value)

    def __init__(
        self,
        registry: GuardrailRegistry | None = None,
        *,
        policy_identity: str = "AIPE_M2_R2_MACHINE_GUARDRAIL",
        policy_version: str = "1.0.0",
        repository_binding: TrustedRepositoryBinding | None = None,
        allow_test_repository_binding: bool = False,
    ) -> None:
        self.registry = registry or default_registry()
        resolved = resolve_guardrail_policy()
        if policy_identity != resolved.policy_identity or policy_version != resolved.policy_version:
            raise GuardrailContractError("Evaluator policy must be the resolved shipped policy")
        self.policy_identity = resolved.policy_identity
        self.policy_version = resolved.policy_version
        self.policy_hash = resolved.policy_hash
        trusted_repository_binding = (
            validate_trusted_repository_binding(repository_binding)
            if repository_binding is not None else None
        )
        if (
            trusted_repository_binding is not None
            and trusted_repository_binding.trust_domain == "TEST_RUNTIME"
            and not allow_test_repository_binding
        ):
            raise ValueError("Test repository binding is unavailable outside test runtime setup")
        self._runtime_context = _GuardrailRuntimeContext(trusted_repository_binding)

    @property
    def repository_binding(self) -> TrustedRepositoryBinding | None:
        return self._runtime_context.repository_binding

    def evaluate(
        self,
        candidate_value: Mapping[str, Any],
        delta_value: Mapping[str, Any],
        authority_snapshot_value: Mapping[str, Any],
        authority_view_value: Mapping[str, Any] | None = None,
        *,
        shadow_execution_id: str = "M2_R2_SHADOW_EVALUATION",
        authority_evaluation_binding_value: Mapping[str, Any] | None = None,
    ) -> GuardrailEvaluation:
        # Validation returns copies.  No input object is retained or mutated.
        candidate = validate_candidate_artifact(copy.deepcopy(dict(candidate_value)))
        delta = validate_delta(copy.deepcopy(dict(delta_value)))
        snapshot = validate_authority_snapshot(copy.deepcopy(dict(authority_snapshot_value)))
        view = None
        if authority_view_value is not None:
            view = validate_authority_view(
                copy.deepcopy(dict(authority_view_value)), snapshot
            )
        evaluation_binding = None
        if authority_evaluation_binding_value is not None:
            evaluation_binding = validate_authority_evaluation_binding(
                copy.deepcopy(dict(authority_evaluation_binding_value)),
                snapshot,
                candidate,
                delta,
                shadow_execution_id,
                repository_binding=self.repository_binding,
            )
        preflight = self._binding_findings(
            candidate, delta, snapshot, evaluation_binding, shadow_execution_id
        )
        from aipe_vnext_m2.production.support import validate_support_integrity
        try:
            validate_support_integrity(candidate, delta, snapshot, self.repository_binding)
        except (ValueError, OSError, KeyError, CandidateError) as exc:
            definition = self.registry.for_responsibility(GuardrailResponsibility.SOURCE)
            preflight.append(self._finding(definition, GuardrailDecision.BLOCK, str(exc), delta["delta_id"], (), ()))
        derived = derive_hard_claims(candidate, delta)
        claims = self._claims(derived, delta)
        facts = tuple(copy.deepcopy(snapshot["facts"]))
        results = []
        for definition in self.registry.ordered():
            findings = [item for item in preflight if item.responsibility == definition.responsibility.value]
            for claim in claims:
                if claim.get("responsibility") == definition.responsibility.value:
                    findings.extend(self._evaluate_claim(definition, claim, facts))
            decision = self._aggregate(item.decision for item in findings)
            results.append(ResponsibilityEvaluation(
                definition.guardrail_id,
                definition.responsibility.value,
                decision,
                tuple(sorted(findings, key=lambda item: (item.reason_code, item.affected_delta_items))),
            ))
        registered = tuple(item.responsibility.value for item in self.registry.ordered())
        evaluated = tuple(item.responsibility for item in results)
        coverage = coverage_evidence(derived, registered, evaluated)
        if coverage["uncovered_claims"]:
            definition = self.registry.for_responsibility(GuardrailResponsibility.VERSION)
            coverage_findings = tuple(
                self._finding(
                    definition,
                    GuardrailDecision.BLOCK,
                    "GUARDRAIL_COVERAGE_INCOMPLETE",
                    str(item["source_path"]),
                    (),
                    (str(item["claim_id"]),),
                )
                for item in coverage["uncovered_claims"]
            )
            results = [
                ResponsibilityEvaluation(
                    item.guardrail_id,
                    item.responsibility,
                    self._aggregate((item.decision, GuardrailDecision.BLOCK)),
                    tuple(sorted((*item.findings, *coverage_findings), key=lambda finding: finding.reason_code)),
                ) if item.responsibility == GuardrailResponsibility.VERSION.value else item
                for item in results
            ]
        aggregate = self._aggregate(item.decision for item in results)
        verdict_ref = (
            f"M2-R2::{self.policy_identity}@{self.policy_version}::{self.policy_hash}::"
            f"{snapshot['snapshot_id']}@{snapshot['snapshot_version']}::{snapshot['authority_snapshot_hash']}::"
            f"{delta['delta_id']}::{delta['delta_hash']}::{coverage['coverage_evidence_hash']}"
        )
        return GuardrailEvaluation(
            verdict_ref=verdict_ref,
            decision=aggregate,
            candidate_id=candidate["candidate_id"],
            base_candidate_version=delta["base_candidate_version"],
            delta_id=delta["delta_id"],
            delta_content_hash=delta["delta_hash"],
            guardrail_policy_identity=self.policy_identity,
            guardrail_policy_version=self.policy_version,
            guardrail_policy_hash=self.policy_hash,
            authority_snapshot_identity=snapshot["snapshot_id"],
            authority_snapshot_version=snapshot["snapshot_version"],
            authority_snapshot_hash=snapshot["authority_snapshot_hash"],
            responsibility_results=tuple(results),
            derived_claims=tuple(coverage["derived_claims"]),
            required_responsibilities=tuple(coverage["required_responsibilities"]),
            evaluated_responsibilities=tuple(coverage["evaluated_responsibilities"]),
            coverage_status=str(coverage["coverage_status"]),
            uncovered_claims=tuple(coverage["uncovered_claims"]),
            coverage_evidence_hash=str(coverage["coverage_evidence_hash"]),
            shadow_execution_id=shadow_execution_id,
            authority_view_id=view["view_id"] if view is not None else None,
            authority_view_hash=view["view_hash"] if view is not None else None,
            authority_evaluation_binding_id=(
                evaluation_binding["binding_id"] if evaluation_binding is not None else None
            ),
            authority_evaluation_binding_hash=(
                evaluation_binding["binding_hash"] if evaluation_binding is not None else None
            ),
            repository_binding_id=(
                evaluation_binding["repository_binding_id"] if evaluation_binding is not None else None
            ),
            repository_binding_hash=(
                evaluation_binding["repository_binding_hash"] if evaluation_binding is not None else None
            ),
        )

    @staticmethod
    def _aggregate(decisions: Iterable[GuardrailDecision]) -> GuardrailDecision:
        return max(decisions, key=lambda item: _PRIORITY[item], default=GuardrailDecision.PASS)

    def _binding_findings(
        self,
        candidate: Mapping[str, Any],
        delta: Mapping[str, Any],
        snapshot: Mapping[str, Any],
        evaluation_binding: Mapping[str, Any] | None,
        shadow_execution_id: str,
    ) -> list[GuardrailFinding]:
        findings = []
        version_applicable = (
            snapshot["candidate_version"] == candidate["candidate_version"]
            or evaluation_binding is not None
        )
        execution_applicable = (
            snapshot.get("shadow_execution_id") is None
            or snapshot["shadow_execution_id"] == shadow_execution_id
        )
        checks = (
            (delta["base_candidate_id"] == candidate["candidate_id"], "DELTA_CANDIDATE_ID_MISMATCH"),
            (delta["base_candidate_version"] == candidate["candidate_version"], "DELTA_BASE_VERSION_STALE"),
            (snapshot["candidate_id"] == candidate["candidate_id"], "AUTHORITY_CANDIDATE_ID_MISMATCH"),
            (version_applicable, "AUTHORITY_SNAPSHOT_STALE"),
            (execution_applicable, "AUTHORITY_SNAPSHOT_EXECUTION_MISMATCH"),
            (snapshot["policy_identity"] == self.policy_identity, "GUARDRAIL_POLICY_IDENTITY_MISMATCH"),
            (snapshot["policy_version"] == self.policy_version, "GUARDRAIL_POLICY_VERSION_MISMATCH"),
            (snapshot["policy_hash"] == self.policy_hash, "GUARDRAIL_POLICY_HASH_MISMATCH"),
        )
        definition = self.registry.for_responsibility(GuardrailResponsibility.VERSION)
        for passed, code in checks:
            if not passed:
                findings.append(self._finding(definition, GuardrailDecision.BLOCK, code, delta["delta_id"], (), (snapshot["snapshot_id"],)))
        return findings

    @staticmethod
    def _claims(derived: Iterable[Any], delta: Mapping[str, Any]) -> tuple[dict[str, Any], ...]:
        claims: list[dict[str, Any]] = []
        for item in derived:
            claim = copy.deepcopy(dict(item.claim))
            if claim.pop("preflight_only", False) or claim.get("responsibility") is None:
                continue
            claims.append(claim)
        for hint in producer_claim_hints(delta):
            hint = copy.deepcopy(hint)
            hint.pop("basis_integrity", None)
            claims.append(hint)
        allowed = {item.value for item in GuardrailResponsibility}
        normalized = []
        for index, claim in enumerate(claims):
            if not isinstance(claim, Mapping) or claim.get("responsibility") not in allowed:
                raise GuardrailContractError(f"Invalid guardrail claim at index {index}")
            if not isinstance(claim.get("subject_ref"), str) or not claim["subject_ref"]:
                raise GuardrailContractError(f"Guardrail claim subject_ref missing at index {index}")
            normalized.append(dict(claim))
        return tuple(normalized)

    def _evaluate_claim(
        self,
        definition: GuardrailDefinition,
        claim: Mapping[str, Any],
        facts: tuple[Mapping[str, Any], ...],
    ) -> list[GuardrailFinding]:
        if claim.get("basis_integrity"):
            forbidden = [f for f in facts if f["subject_ref"] == claim["subject_ref"] and f.get("status") == "ACTIVE" and f.get("effect") == "FORBID"]
            if forbidden:
                return [self._finding(definition, GuardrailDecision.BLOCK, "HARD_AUTHORITY_FORBIDS_CLAIM", claim["affected_delta_item"], (), ())]
            return []
        subject = claim["subject_ref"]
        affected = str(claim.get("affected_delta_item", subject))
        matching = [fact for fact in facts if fact["responsibility"] == definition.responsibility.value and fact["subject_ref"] == subject]
        active = [fact for fact in matching if fact.get("status") == "ACTIVE"]
        authority_refs = tuple(sorted({str(fact["authority_ref"]) for fact in matching}))
        evidence_refs = tuple(sorted({str(fact["fact_id"]) for fact in matching}))
        effects = {str(fact.get("effect", "ALLOW")) for fact in active}
        if "ALLOW" in effects and "FORBID" in effects:
            return [self._finding(definition, GuardrailDecision.CONFLICT, "ACTIVE_AUTHORITY_CONFLICT", affected, authority_refs, evidence_refs)]
        if not active:
            if definition.responsibility is GuardrailResponsibility.DECISION and claim.get("material_authority_required"):
                decision, code = GuardrailDecision.REQUIRES_DECISION, "MATERIAL_PRODUCT_AUTHORITY_MISSING"
            elif definition.responsibility is GuardrailResponsibility.DECISION and claim.get("dependency_only"):
                decision, code = GuardrailDecision.BLOCK, "ACCEPTED_DECISION_REFERENCE_INVALID"
            else:
                decision, code = GuardrailDecision.BLOCK, "ACTIVE_AUTHORITY_NOT_FOUND"
            return [self._finding(definition, decision, code, affected, authority_refs, evidence_refs)]
        if "FORBID" in effects:
            return [self._finding(definition, GuardrailDecision.BLOCK, "HARD_AUTHORITY_FORBIDS_CLAIM", affected, authority_refs, evidence_refs)]
        failures = self._hard_mismatches(definition.responsibility, claim, active)
        return [self._finding(definition, GuardrailDecision.BLOCK, code, affected, authority_refs, evidence_refs) for code in failures]

    @staticmethod
    def _hard_mismatches(
        responsibility: GuardrailResponsibility,
        claim: Mapping[str, Any],
        facts: list[Mapping[str, Any]],
    ) -> list[str]:
        failures: list[str] = []
        for fact in facts:
            if claim.get("entity_type") and fact.get("entity_type") and claim["entity_type"] != fact["entity_type"]:
                failures.append("REFERENCE_ENTITY_TYPE_MISMATCH")
            if claim.get("application_ref") and fact.get("application_ref") and claim["application_ref"] != fact["application_ref"]:
                failures.append("CROSS_APPLICATION_AUTHORITY_MISMATCH")
            allowed = fact.get("allowed_values")
            value = claim.get("value")
            if allowed is not None and value is not None:
                claimed = set(value if isinstance(value, list) else [value])
                if not claimed.issubset(set(allowed)):
                    failures.append("CLAIM_EXCEEDS_AUTHORIZED_VALUES")
            if "required_value" in fact and value is not None and value != fact["required_value"]:
                failures.append("ACCEPTED_AUTHORITY_VALUE_VIOLATION")
        if responsibility is GuardrailResponsibility.CAPABILITY:
            statuses = {str(fact.get("capability_status")) for fact in facts}
            if claim.get("capability_view") == "EXECUTION" and not statuses & _EXECUTION_AVAILABLE:
                failures.append("EXECUTION_CAPABILITY_NOT_AVAILABLE")
            if claim.get("capability_view") == "PRODUCT" and not statuses & _PRODUCT_CAPABILITY:
                failures.append("PRODUCT_CAPABILITY_NOT_ESTABLISHED")
        if responsibility is GuardrailResponsibility.ACTION_EXECUTABILITY:
            required_inputs = set(claim.get("required_inputs", ()))
            established = {str(item) for fact in facts for item in fact.get("established_inputs", ())}
            if required_inputs and not required_inputs.issubset(established):
                failures.append("ACTION_REQUIRED_INPUT_NOT_ESTABLISHED")
            if claim.get("mutation") and not any(fact.get("mutation_authority") for fact in facts):
                failures.append("ACTION_MUTATION_AUTHORITY_MISSING")
        if responsibility is GuardrailResponsibility.CROSS_APPLICATION:
            pair = [claim.get("source_application_ref"), claim.get("target_application_ref")]
            allowed_pairs = [item for fact in facts for item in fact.get("allowed_pairs", ())]
            if all(pair) and pair not in allowed_pairs and tuple(pair) not in map(tuple, allowed_pairs):
                failures.append("CROSS_APPLICATION_PATH_UNAUTHORIZED")
        if responsibility is GuardrailResponsibility.CANDIDATE_STATE:
            maturity = claim.get("value")
            allowed = {str(item) for fact in facts for item in fact.get("allowed_maturities", ())}
            if maturity is not None and allowed and maturity not in allowed:
                failures.append("DELTA_NOT_ALLOWED_AT_CANDIDATE_MATURITY")
        return sorted(set(failures))

    @staticmethod
    def _finding(
        definition: GuardrailDefinition,
        decision: GuardrailDecision,
        reason_code: str,
        affected: str,
        authority_refs: Iterable[str],
        evidence_refs: Iterable[str],
    ) -> GuardrailFinding:
        return GuardrailFinding(
            definition.guardrail_id,
            definition.responsibility.value,
            decision,
            reason_code,
            (affected,),
            tuple(sorted(authority_refs)),
            tuple(sorted(evidence_refs)),
        )
