from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence


BINDING_VERDICTS = {
    "VALID_BINDING", "LEAKED_BINDING", "MISSING_REQUIRED_BINDING",
    "SUPERSEDED_ACTION_BINDING", "NON_ACTION_REQUIREMENT_BINDING",
    "COMPOSITE_PARENT_AS_EXECUTABLE_BINDING", "WRONG_PAGE_TASK",
    "WRONG_APPLICATION", "PLACEMENT_CONFLICT", "APPLICABILITY_CONFLICT",
    "ROLE_SCOPE_CONFLICT", "SYSTEM_ACTION_EXPOSED_AS_HUMAN_CONTROL",
    "MACHINE_ENUM_ONLY_BINDING", "INSUFFICIENT_AUTHORITY", "NOT_APPLICABLE",
}

NAVIGATION_ROLE_VERDICTS = {
    "VALID_ROLE_SET", "CHARACTER_SPLIT_CORRUPTION", "UNKNOWN_ROLE",
    "DUPLICATE_ROLE", "WRONG_ROLE_COLLECTION_TYPE", "CROSS_APPLICATION_ROLE_LEAK",
    "PAGE_ROLE_MISMATCH", "EMPTY_ROLE_WITHOUT_PUBLIC_SEMANTICS",
    "AMBIGUOUS_SERIALIZATION",
}


@dataclass(frozen=True)
class RoleCollectionResult:
    verdict: str
    canonical_roles: tuple[str, ...]
    findings: tuple[str, ...]


def normalize_role_collection(
    value: Any,
    canonical_roles: Iterable[str],
    aliases: Mapping[str, str] | None = None,
    *,
    public_semantics: bool = False,
) -> RoleCollectionResult:
    """Normalize only explicit collections or JSON arrays; never split role strings."""
    registry = {str(role) for role in canonical_roles}
    alias_map = {str(key): str(item) for key, item in (aliases or {}).items()}
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.startswith("["):
            if len(stripped) == 1:
                return RoleCollectionResult("CHARACTER_SPLIT_CORRUPTION", (), (stripped,))
            return RoleCollectionResult("AMBIGUOUS_SERIALIZATION", (), (stripped,))
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError:
            return RoleCollectionResult("AMBIGUOUS_SERIALIZATION", (), (stripped,))
    if not isinstance(value, (list, tuple)):
        return RoleCollectionResult("WRONG_ROLE_COLLECTION_TYPE", (), (type(value).__name__,))
    if not value:
        verdict = "VALID_ROLE_SET" if public_semantics else "EMPTY_ROLE_WITHOUT_PUBLIC_SEMANTICS"
        return RoleCollectionResult(verdict, (), ())
    if any(not isinstance(item, str) for item in value):
        return RoleCollectionResult("WRONG_ROLE_COLLECTION_TYPE", (), ())
    mapped = [alias_map.get(item, item) for item in value]
    if mapped and all(len(item) == 1 for item in mapped) and any(item not in registry for item in mapped):
        return RoleCollectionResult("CHARACTER_SPLIT_CORRUPTION", (), tuple(sorted(set(mapped))))
    if len(mapped) != len(set(mapped)):
        return RoleCollectionResult("DUPLICATE_ROLE", tuple(dict.fromkeys(mapped)), ())
    unknown = sorted(set(mapped) - registry)
    if unknown:
        # A list made entirely of one-character tokens is a known corruption class.
        verdict = "CHARACTER_SPLIT_CORRUPTION" if all(len(item) == 1 for item in mapped) else "UNKNOWN_ROLE"
        return RoleCollectionResult(verdict, (), tuple(unknown))
    return RoleCollectionResult("VALID_ROLE_SET", tuple(sorted(mapped)), ())


def binding_verdict(record: Mapping[str, Any]) -> str:
    """Fail-closed binding verdict; machine enum never supplies business support."""
    if not record.get("authority_safe"):
        return "INSUFFICIENT_AUTHORITY"
    if record.get("machine_enum_only"):
        return "MACHINE_ENUM_ONLY_BINDING"
    if record.get("historical_lineage_status") == "SUPERSEDED":
        return "SUPERSEDED_ACTION_BINDING"
    if record.get("executability_status") == "NON_EXECUTABLE_REQUIREMENT":
        return "NON_ACTION_REQUIREMENT_BINDING"
    if record.get("composite_parent") and not record.get("strict_executable"):
        return "COMPOSITE_PARENT_AS_EXECUTABLE_BINDING"
    if record.get("actor_kind") == "SYSTEM" and record.get("human_control"):
        return "SYSTEM_ACTION_EXPOSED_AS_HUMAN_CONTROL"
    if not record.get("application_support"):
        return "WRONG_APPLICATION"
    if not record.get("page_task_support") or not record.get("business_semantic_support"):
        return "WRONG_PAGE_TASK"
    if record.get("placement_support") is False:
        return "PLACEMENT_CONFLICT"
    if record.get("applicability_support") is False:
        return "APPLICABILITY_CONFLICT"
    if record.get("role_scope_support") is False:
        return "ROLE_SCOPE_CONFLICT"
    if record.get("ui_carrier_required") and not record.get("ui_carrier_support"):
        return "MISSING_REQUIRED_BINDING"
    if not record.get("strict_executable"):
        return "NOT_APPLICABLE"
    return "VALID_BINDING"


def navigation_role_verdict(
    value: Any,
    canonical_roles: Iterable[str],
    expected_roles: Iterable[str],
    aliases: Mapping[str, str] | None = None,
    *,
    application_roles: Iterable[str] = (),
    public_semantics: bool = False,
) -> dict[str, Any]:
    normalized = normalize_role_collection(value, canonical_roles, aliases, public_semantics=public_semantics)
    expected = tuple(sorted(set(map(str, expected_roles))))
    verdict = normalized.verdict
    if verdict == "VALID_ROLE_SET":
        app_roles = set(map(str, application_roles))
        if app_roles and not set(normalized.canonical_roles).issubset(app_roles):
            verdict = "CROSS_APPLICATION_ROLE_LEAK"
        elif normalized.canonical_roles != expected:
            verdict = "PAGE_ROLE_MISMATCH"
    return {
        "verdict": verdict,
        "canonical_roles": list(normalized.canonical_roles),
        "expected_roles": list(expected),
        "findings": list(normalized.findings),
    }


def aggregate_machine_gates(
    binding_records: Sequence[Mapping[str, Any]],
    navigation_records: Sequence[Mapping[str, Any]],
    *,
    semantic_support_not_stale: bool,
    protected_invariance: bool,
    independent_binding_agreement: bool,
    independent_navigation_agreement: bool,
) -> dict[str, Any]:
    binding_verdicts = [str(item.get("binding_verdict")) for item in binding_records]
    nav_verdicts = [str(item.get("verdict")) for item in navigation_records]
    valid = binding_verdicts.count("VALID_BINDING")
    expected = sum(bool(item.get("expected_binding")) for item in binding_records)
    false_positive = sum(bool(item.get("current_binding")) and not bool(item.get("expected_binding")) for item in binding_records)
    false_negative = sum(bool(item.get("expected_binding")) and not bool(item.get("proposed_binding")) for item in binding_records)
    precision = 1.0 if valid + false_positive == 0 else valid / (valid + false_positive)
    recall = 1.0 if expected == 0 else (expected - false_negative) / expected
    checks = {
        "MG-C30-SEMANTIC-SUPPORT-NOT-STALE": semantic_support_not_stale,
        "MG-C30-NO-MACHINE-ENUM-ONLY-BINDING": "MACHINE_ENUM_ONLY_BINDING" not in binding_verdicts,
        "MG-C30-PAGE-TASK-ACTION-SEMANTIC-AGREEMENT": "WRONG_PAGE_TASK" not in [v for v, r in zip(binding_verdicts, binding_records) if r.get("proposed_binding")],
        "MG-C30-ACTION-PLACEMENT-AGREEMENT": "PLACEMENT_CONFLICT" not in binding_verdicts,
        "MG-C30-RECORD-APPLICABILITY-AGREEMENT": "APPLICABILITY_CONFLICT" not in binding_verdicts,
        "MG-C30-STRICT-EXECUTABILITY": all(not r.get("proposed_binding") or r.get("strict_executable") for r in binding_records),
        "MG-C30-NO-SUPERSEDED-ACTIVE-BINDING": all(not r.get("proposed_binding") or r.get("historical_lineage_status") != "SUPERSEDED" for r in binding_records),
        "MG-C30-NO-NONACTION-EXECUTABLE-BINDING": all(not r.get("proposed_binding") or r.get("executability_status") != "NON_EXECUTABLE_REQUIREMENT" for r in binding_records),
        "MG-C30-HUMAN-SYSTEM-CARRIER-INTEGRITY": all(not r.get("proposed_binding") or r.get("binding_verdict") != "SYSTEM_ACTION_EXPOSED_AS_HUMAN_CONTROL" for r in binding_records),
        "MG-C30-BINDING-PRECISION": precision == 1.0,
        "MG-C30-BINDING-RECALL": recall == 1.0,
        "MG-C30-NAV-ROLE-ATOMICITY": "WRONG_ROLE_COLLECTION_TYPE" not in nav_verdicts,
        "MG-C30-NAV-ROLE-CANONICAL-ID": "UNKNOWN_ROLE" not in nav_verdicts,
        "MG-C30-NAV-NO-CHARACTER-SPLIT": "CHARACTER_SPLIT_CORRUPTION" not in nav_verdicts,
        "MG-C30-NAV-PAGE-ROLE-AGREEMENT": "PAGE_ROLE_MISMATCH" not in nav_verdicts,
        "MG-C30-CROSS-APPLICATION-ISOLATION": not any(v in {"WRONG_APPLICATION", "CROSS_APPLICATION_ROLE_LEAK"} for v in binding_verdicts + nav_verdicts),
        "MG-C30-INDEPENDENT-BINDING-REVALIDATION": independent_binding_agreement,
        "MG-C30-INDEPENDENT-NAV-REVALIDATION": independent_navigation_agreement,
        "MG-C30-PROTECTED-SEMANTIC-INVARIANCE": protected_invariance,
    }
    checks["MG-C30-AGGREGATE"] = all(checks.values())
    return {
        "status": "PASS" if checks["MG-C30-AGGREGATE"] else "FAIL",
        "gates": {key: "PASS" if value else "FAIL" for key, value in checks.items()},
        "metrics": {"binding_precision": precision, "binding_recall": recall, "false_positive": false_positive, "false_negative": false_negative},
    }
