from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Mapping, MutableMapping, Optional, Sequence, Tuple


REQUIRED_PROVIDER_CAPABILITIES = frozenset({"capability_check", "finding_validation", "finding_import"})


@dataclass(frozen=True)
class SecurityProvider:
    provider_id: str
    provider_kind: str
    available: bool
    capabilities: frozenset[str]
    execute: Callable[[str], Mapping[str, Any]]


class SecurityProviderRegistry:
    def __init__(self, providers: Iterable[SecurityProvider] = ()) -> None:
        self.providers = {item.provider_id: item for item in providers}

    def resolve(self, preferences: Sequence[str] = ()) -> Optional[SecurityProvider]:
        ordered = list(preferences) + sorted(set(self.providers) - set(preferences))
        for provider_id in ordered:
            provider = self.providers.get(provider_id)
            if (provider and provider.available and REQUIRED_PROVIDER_CAPABILITIES <= provider.capabilities
                    and provider.capabilities.intersection({"scan", "review"})):
                return provider
        return None


class EnhancedSecurityOrchestrator:
    """Provider-neutral enhanced review; execution is impossible without human RUN."""

    def __init__(self, registry: SecurityProviderRegistry, *,
                 result_store: Optional[MutableMapping[str, Dict[str, Any]]] = None) -> None:
        self.registry = registry
        self._committed = result_store if result_store is not None else {}

    def run(self, *, decision: str, review_id: str,
            provider_preferences: Sequence[str] = ()) -> Dict[str, Any]:
        if decision != "REQUESTED_BY_HUMAN":
            raise PermissionError("ENHANCED_SECURITY_REVIEW_NOT_REQUESTED_BY_HUMAN")
        if review_id in self._committed:
            return dict(self._committed[review_id])
        provider = self.registry.resolve(provider_preferences)
        if provider is None:
            result = self._result(review_id, "ENHANCED_SECURITY_REVIEW_UNAVAILABLE", None)
        else:
            try:
                supplied = dict(provider.execute(review_id))
                result = self._result(review_id, str(supplied.get("status", "PASS")), provider.provider_id,
                                      int(supplied.get("finding_count", 0)),
                                      tuple(supplied.get("unresolved_blockers", ())),
                                      tuple(supplied.get("evidence_refs", ())))
            except Exception:
                result = self._result(review_id, "SECURITY_PROVIDER_TECHNICAL_FAILURE", provider.provider_id)
        self._committed[review_id] = result
        return dict(result)

    @staticmethod
    def _result(review_id: str, status: str, provider_id: Optional[str], finding_count: int = 0,
                blockers: Tuple[str, ...] = (), evidence_refs: Tuple[str, ...] = ()) -> Dict[str, Any]:
        return {"schema_version": "AIPE_SECURITY_REVIEW_RESULT_V1", "review_id": review_id,
                "decision": "REQUESTED_BY_HUMAN", "status": status, "provider_id": provider_id,
                "finding_count": finding_count, "unresolved_blockers": list(blockers),
                "evidence_refs": list(evidence_refs)}


class SecurityFindingLifecycle:
    @staticmethod
    def remediation_authority(finding: Mapping[str, Any], validation: Mapping[str, Any], *,
                              within_authorized_envelope: bool, product_delta: bool = False,
                              authorization_delta: bool = False, architecture_change: bool = False) -> str:
        if validation.get("finding_id") != finding.get("finding_id") or validation.get("result") != "VALID":
            raise ValueError("SECURITY_REMEDIATION_REQUIRES_VALIDATED_FINDING")
        classification = finding.get("classification")
        if classification == "SECURITY_FINDING_UNVERIFIED":
            raise ValueError("SECURITY_FINDING_CLASSIFICATION_REQUIRES_VALIDATION")
        if classification in {"SECURITY_POLICY_GAP", "ARCHITECTURAL_SECURITY_CHANGE"}:
            return "HUMAN_REQUIRED"
        if not within_authorized_envelope or product_delta or authorization_delta or architecture_change:
            return "HUMAN_REQUIRED"
        return "AUTO_WITHIN_ENVELOPE"

    @staticmethod
    def hg_d2_blockers(findings: Iterable[Mapping[str, Any]],
                       validations: Mapping[str, Mapping[str, Any]],
                       remediated_finding_ids: Iterable[str] = ()) -> Tuple[str, ...]:
        remediated = set(remediated_finding_ids)
        return tuple(sorted(str(item["finding_id"]) for item in findings
                            if item.get("severity") in {"HIGH", "CRITICAL"}
                            and validations.get(str(item.get("finding_id")), {}).get("result") == "VALID"
                            and item.get("finding_id") not in remediated))


class SecurityRemediationBudget:
    def __init__(self, max_rounds: int = 3) -> None:
        if max_rounds != 3:
            raise ValueError("SECURITY_REMEDIATION_BUDGET_MUST_BE_THREE")
        self.max_rounds = max_rounds
        self.used = 0

    def consume(self) -> int:
        if self.used >= self.max_rounds:
            raise RuntimeError("SECURITY_REMEDIATION_EXHAUSTED")
        self.used += 1
        return self.used

    def state(self, *, general_repair_round: int) -> Dict[str, int]:
        return {"general_repair_round": general_repair_round,
                "security_remediation_round": self.used, "security_remediation_max_rounds": self.max_rounds}
