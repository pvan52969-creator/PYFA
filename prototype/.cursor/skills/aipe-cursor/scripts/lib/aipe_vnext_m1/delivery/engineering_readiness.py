from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Tuple


@dataclass(frozen=True)
class EngineeringDecisionReadiness:
    status: str
    blockers: Tuple[str, ...] = ()
    deferred_implementation_decisions: Tuple[str, ...] = ()


class EngineeringDecisionReadinessValidator:
    """Fail HG-D1 closed until architecture-level choices are meaningful."""

    REQUIRED = (
        "application_architecture",
        "frontend_framework",
        "backend_framework",
        "persistence_strategy",
        "authentication_strategy",
        "authorization_strategy",
        "module_boundaries",
        "test_strategy",
        "runtime_local_build",
    )
    UNRESOLVED = frozenset({
        "", "UNRESOLVED", "DEFERRED", "DEFERRED_WITHIN_AUTHORIZED_SCOPE", "TBD", "UNKNOWN",
    })

    @staticmethod
    def _status_and_selection(value: Any) -> Tuple[str, str]:
        if isinstance(value, Mapping):
            status = str(value.get("status", "")).upper()
            selection = str(value.get("selection") or value.get("decision") or value.get("value") or "").strip()
            return status, selection
        raw = str(value or "").strip()
        return raw.upper(), raw

    def validate(self, baseline: Mapping[str, Any], *, frontend_applicable: bool = True,
                 backend_applicable: bool = True, persistence_required: bool = True,
                 application_applicability: Mapping[str, Any] | None = None) -> EngineeringDecisionReadiness:
        decisions = baseline.get("engineering_decisions", {})
        blockers = []
        if application_applicability is not None:
            frontend_applicable = application_applicability.get("frontend_framework") != "NOT_APPLICABLE"
            backend_applicable = application_applicability.get("backend_framework") != "NOT_APPLICABLE"
            persistence_required = application_applicability.get("persistence_strategy") == "REQUIRED"
        applicability = {
            "frontend_framework": frontend_applicable,
            "backend_framework": backend_applicable,
            "persistence_strategy": persistence_required,
        }
        for key in self.REQUIRED:
            status, selection = self._status_and_selection(decisions.get(key))
            applicable = applicability.get(key, True)
            if not applicable and status == "NOT_APPLICABLE":
                continue
            if not applicable and status in {"RESOLVED", "NOT_APPLICABLE"}:
                continue
            if status in self.UNRESOLVED or selection.upper() in self.UNRESOLVED:
                blockers.append(f"HG_D1_ENGINEERING_DECISION_UNRESOLVED:{key}")
                continue
            if status not in {"RESOLVED", "RESOLVED_OR_NOT_APPLICABLE"}:
                blockers.append(f"HG_D1_ENGINEERING_DECISION_STATUS_INVALID:{key}")
                continue
            if not selection or selection.upper() in {"RESOLVED", "RESOLVED_OR_NOT_APPLICABLE"}:
                blockers.append(f"HG_D1_ENGINEERING_DECISION_NOT_MEANINGFUL:{key}")

        scope = baseline.get("implementation_scope", {})
        if not any(scope.get(key) for key in ("frontend_pages", "backend_modules", "api_groups", "modules")):
            blockers.append("HG_D1_BUILD_SCOPE_MISSING")
        if not baseline.get("quality_gates"):
            blockers.append("HG_D1_TEST_STRATEGY_MISSING")
        authorization = baseline.get("authorization_scope", baseline.get("authorization_boundary", {}))
        if not authorization:
            blockers.append("HG_D1_AUTHORIZATION_SCOPE_MISSING")
        if "risk_summary" not in baseline:
            blockers.append("HG_D1_RISK_SUMMARY_MISSING")

        deferred = tuple(str(item) for item in baseline.get("deferred_implementation_decisions", ()))
        return EngineeringDecisionReadiness(
            "READY" if not blockers else "NOT_READY", tuple(blockers), deferred
        )
