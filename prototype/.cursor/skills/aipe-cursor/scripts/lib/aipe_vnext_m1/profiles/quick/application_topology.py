from __future__ import annotations

import ast
import hashlib
import json
import re
from collections import Counter
from typing import Any, Dict, Iterable, Mapping, Sequence


APPLICATION_TYPES = {"FRONTEND", "BACKEND_API", "WORKER", "BATCH", "INTEGRATION", "OTHER_RUNTIME"}
IMPLEMENTATION_STATES = {"ACTIVE", "RESERVED", "PLANNED"}
CAPABILITY_VALUES = {"REQUIRED", "NOT_APPLICABLE", "AUTO"}
APPLICABILITY_VALUES = {"REQUIRED", "OPTIONAL", "NOT_APPLICABLE"}
APPLICATION_REF_PATTERN = re.compile(r"^[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)*$")
UI_CAPABILITY_TARGETS = {
    "navigation": {
        "CANONICAL_NAVIGATION_DERIVATION", "NAVIGATION_AUTHORITY_VALIDATION",
        "MG_FULL_PROTOTYPE_NAVIGATION_INTEGRITY",
    },
    "page_experience": {
        "AGGREGATE_PAGE_DISCOVERY", "PAGE_COMPOSITION_DERIVATION", "PAGE_COMPOSITION_AUTHORITY_VALIDATION",
        "HG_Q2_PAGE_COMPOSITION_COMPLETENESS", "SPECIAL_PAGE_DISCOVERY", "SPECIAL_PAGE_EXPERIENCE_DERIVATION",
        "SPECIAL_PAGE_EXPERIENCE_AUTHORITY_VALIDATION", "HG_Q2_SPECIAL_PAGE_EXPERIENCE_COMPLETENESS",
        "SECTION_EXPERIENCE_DERIVATION", "SECTION_EXPERIENCE_AUTHORITY_VALIDATION", "PAGE_USER_TASK_DERIVATION",
        "PAGE_EXPERIENCE_DERIVATION", "PAGE_EXPERIENCE_AUTHORITY_VALIDATION", "ROLE_SPECIFIC_PAGE_PROJECTION",
        "LIST_EXPERIENCE_DERIVATION", "ACTION_PLACEMENT_DERIVATION", "UI_LABEL_PROJECTION",
        "PAGE_RENDERER_SELECTION", "HG_Q2_PAGE_EXPERIENCE_COMPLETENESS", "ACTION_CARRIER_EXPERIENCE_DERIVATION",
        "ACTION_CARRIER_EXPERIENCE_AUTHORITY_VALIDATION", "PAGE_EXPERIENCE_SEMANTIC_CONTEXT_BUILD",
        "PRIMARY_USER_TASK_SEMANTIC_VALIDATION", "ROLE_VARIANT_INTEGRITY_VALIDATION",
        "PAGE_ARCHETYPE_TASK_COMPATIBILITY", "TASK_ACTION_COMPATIBILITY", "TASK_MUTABILITY_COMPATIBILITY",
        "CROSS_APPLICATION_SEMANTIC_ISOLATION", "HG_Q2_PAGE_EXPERIENCE_SEMANTIC_INTEGRITY",
    },
    "prototype": {
        "PROTOTYPE_EXECUTION_PLANNING", "BUNDLE_CONTRACT_PREPARATION", "EXTERNAL_PROMPT_PREFLIGHT",
        "EXTERNAL_EXECUTION_REQUEST", "EXTERNAL_ARTIFACT_INTAKE", "PROTOTYPE_ALIGNMENT",
        "GOAL_PROTOTYPE_PLANNING", "PAGE_GOAL_PREPARE", "PAGE_CANONICAL_PREFLIGHT",
        "PAGE_IMPLEMENTATION_PLAN", "PAGE_PROTOTYPE_IMPLEMENTATION", "STATIC_VALIDATION", "BROWSER_VALIDATION",
        "PAGE_ALIGNMENT_REVIEW", "PROVISIONAL_PAGE_BASELINE", "NEXT_PAGE_GOAL", "FULL_PROTOTYPE_REVIEW",
    },
    "responsive": {"RESPONSIVE_VALIDATION"},
}
TARGET_CAPABILITY = {target: capability for capability, targets in UI_CAPABILITY_TARGETS.items() for target in targets}


def _canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def topology_hash(topology: Mapping[str, Any]) -> str:
    value = dict(topology)
    value.pop("topology_hash", None)
    return _canonical_hash(value)


def application_counts(topology: Mapping[str, Any]) -> Dict[str, int]:
    apps = list(topology.get("applications", ()))
    counts = Counter(str(app.get("application_type")) for app in apps)
    return {
        "application_count": len(apps),
        "frontend_count": counts["FRONTEND"],
        "backend_api_count": counts["BACKEND_API"],
        "worker_count": counts["WORKER"],
        "integration_count": counts["INTEGRATION"],
        "ui_application_count": sum(app.get("ui_surface") is True for app in apps),
        "non_ui_application_count": sum(app.get("ui_surface") is False for app in apps),
        "reserved_application_count": sum(app.get("implementation_state") == "RESERVED" for app in apps),
    }


class ApplicationTopologyIntegrityGate:
    gate_id = "MG-APPLICATION-TOPOLOGY-INTEGRITY"

    def evaluate(self, topology: Mapping[str, Any], canonical_role_refs: Iterable[str] = ()) -> Dict[str, Any]:
        findings: list[Dict[str, Any]] = []
        roles = set(canonical_role_refs)
        apps = list(topology.get("applications", ()))
        if not topology.get("product_ref") or not apps:
            findings.append({"code": "TOPOLOGY_COMPLETENESS_MISSING"})
        refs = [str(app.get("application_ref", "")) for app in apps]
        for ref, count in Counter(refs).items():
            if not ref:
                findings.append({"code": "MISSING_APPLICATION_REF"})
            elif not APPLICATION_REF_PATTERN.fullmatch(ref):
                findings.append({"code": "UNSTABLE_APPLICATION_REF", "application_ref": ref})
            if ref and count > 1:
                findings.append({"code": "APPLICATION_REF_COLLISION", "application_ref": ref})
        for app in apps:
            ref = app.get("application_ref")
            app_type = app.get("application_type")
            if app_type not in APPLICATION_TYPES:
                findings.append({"code": "INVALID_APPLICATION_TYPE", "application_ref": ref})
            if not isinstance(app.get("ui_surface"), bool):
                findings.append({"code": "MISSING_UI_SURFACE", "application_ref": ref})
            if app.get("implementation_state") not in IMPLEMENTATION_STATES:
                findings.append({"code": "INVALID_IMPLEMENTATION_STATE", "application_ref": ref})
            project_refs = app.get("project_refs")
            if not isinstance(project_refs, list) or not project_refs or app.get("primary_project_ref") not in project_refs:
                findings.append({"code": "INVALID_PROJECT_BINDING", "application_ref": ref})
            for capability, value in dict(app.get("surface_capabilities", {})).items():
                if capability not in UI_CAPABILITY_TARGETS or value not in CAPABILITY_VALUES:
                    findings.append({"code": "INVALID_SURFACE_CAPABILITY", "application_ref": ref, "capability": capability})
            if set(app.get("allowed_role_refs", ())) - roles:
                findings.append({"code": "INVALID_ROLE_REF", "application_ref": ref})
            authority = app.get("source_authority", {})
            if not authority.get("authority_type") or not authority.get("evidence_refs") or not authority.get("provenance"):
                findings.append({"code": "TOPOLOGY_AUTHORITY_MISSING", "application_ref": ref})
            if app_type != "FRONTEND" and app.get("ui_surface") is True and not authority.get("explicit_ui_override"):
                findings.append({"code": "NON_FRONTEND_UI_SURFACE_WITHOUT_EXPLICIT_AUTHORITY", "application_ref": ref})
        expected_hash = topology_hash(topology)
        if topology.get("topology_hash") != expected_hash:
            findings.append({"code": "TOPOLOGY_HASH_INVALID", "expected": expected_hash})
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": application_counts(topology), "findings": findings}


class ApplicationApplicabilityPolicy:
    policy_id = "AIPE_APPLICATION_APPLICABILITY_POLICY_V1"

    def decide(self, application: Mapping[str, Any], target_ref: str, topology_digest: str,
               *, target_type: str = "GRAPH_NODE") -> Dict[str, Any]:
        capability = TARGET_CAPABILITY.get(target_ref)
        authority_refs = [self.policy_id, topology_digest]
        if not capability:
            applicability, reason = "REQUIRED", "PRODUCT_OR_NON_UI_SPECIFIC_TARGET"
        elif application.get("ui_surface") is not True:
            applicability, reason = "NOT_APPLICABLE", "APPLICATION_HAS_NO_UI_SURFACE"
        else:
            configured = dict(application.get("surface_capabilities", {})).get(capability, "AUTO")
            if configured == "NOT_APPLICABLE":
                applicability, reason = "NOT_APPLICABLE", f"SURFACE_CAPABILITY_{capability.upper()}_NOT_APPLICABLE"
            elif application.get("implementation_state") in {"RESERVED", "PLANNED"} and capability == "prototype":
                applicability, reason = "OPTIONAL", "NON_ACTIVE_APPLICATION_IMPLEMENTATION"
            else:
                applicability, reason = "REQUIRED", f"UI_SURFACE_{capability.upper()}_REQUIRED"
        return {
            "schema_version": "AIPE_APPLICATION_APPLICABILITY_DECISION_V1",
            "application_ref": application.get("application_ref"), "target_ref": target_ref,
            "target_type": target_type, "applicability": applicability, "reason_code": reason,
            "authority_refs": authority_refs, "derived_from_topology_hash": topology_digest,
        }


def evaluate_application_scoped_node(topology: Mapping[str, Any], target_ref: str,
                                     policy: ApplicationApplicabilityPolicy | None = None) -> Dict[str, Any]:
    policy = policy or ApplicationApplicabilityPolicy()
    digest = str(topology.get("topology_hash") or topology_hash(topology))
    decisions = [policy.decide(app, target_ref, digest) for app in topology.get("applications", ())]
    applicable = [item for item in decisions if item["applicability"] != "NOT_APPLICABLE"]
    return {
        "target_ref": target_ref,
        "aggregate_applicability": "NOT_APPLICABLE" if not applicable else "REQUIRED",
        "applicable_application_count": len(applicable),
        "not_applicable_application_count": len(decisions) - len(applicable),
        "decisions": decisions,
    }


def expand_application_scoped_graph(graph: Mapping[str, Any], topology: Mapping[str, Any]) -> Dict[str, Any]:
    results = []
    for node in graph.get("nodes", ()):
        if node.get("scope") != "APPLICATION":
            continue
        selector = node.get("application_selector") or "ALL_APPLICATIONS"
        if selector not in {"ALL_APPLICATIONS", "APPLICABLE_UI_APPLICATIONS", "PROTOTYPE_APPLICATIONS"}:
            raise ValueError(f"UNKNOWN_APPLICATION_SELECTOR:{selector}")
        result = evaluate_application_scoped_node(topology, str(node["node_id"]))
        results.append(result)
    return {"node_results": results, "empty_input_pass_blocked": all(
        result["aggregate_applicability"] != "PASS" for result in results
    )}


def validate_manual_applicability_flag(decision: Mapping[str, Any], caller_required: bool | None,
                                       override_authority_refs: Sequence[str] = ()) -> Dict[str, Any]:
    if caller_required is None:
        return {"status": "PASS"}
    conflict = (caller_required and decision.get("applicability") == "NOT_APPLICABLE") or (
        not caller_required and decision.get("applicability") == "REQUIRED"
    )
    if conflict and not override_authority_refs:
        return {"status": "FAIL", "code": "APPLICATION_APPLICABILITY_AUTHORITY_CONFLICT"}
    return {"status": "PASS", "override_authority_refs": list(override_authority_refs)}


def recover_legacy_topology(product_ref: str, candidates: Sequence[Mapping[str, Any]],
                            source_authority: Mapping[str, Any]) -> Dict[str, Any]:
    ambiguous = [item for item in candidates if item.get("confidence") != "HIGH" or not item.get("application_type")]
    if ambiguous:
        return {"status": "HUMAN_DECISION_REQUIRED", "ambiguous_project_refs": [item.get("project_ref") for item in ambiguous]}
    applications = []
    for item in candidates:
        # Identity is supplied by authority/discovery evidence; filesystem order and names never synthesize it.
        if not item.get("application_ref"):
            return {"status": "HUMAN_DECISION_REQUIRED", "ambiguous_project_refs": [item.get("project_ref")]}
        applications.append({
            "application_ref": item["application_ref"], "human_name": item.get("human_name", item["application_ref"]),
            "application_type": item["application_type"], "project_refs": list(item.get("project_refs") or [item["project_ref"]]),
            "primary_project_ref": item.get("primary_project_ref", item["project_ref"]), "project_path": item.get("project_path"),
            "implementation_state": item.get("implementation_state", "ACTIVE"), "ui_surface": item.get("ui_surface", False),
            "surface_capabilities": dict(item.get("surface_capabilities", {})),
            "audience_categories": list(item.get("audience_categories", ())), "allowed_role_refs": list(item.get("allowed_role_refs", ())),
            "responsibility_tags": list(item.get("responsibility_tags", ())), "source_authority": dict(item["source_authority"]),
        })
    topology = {"schema_version": "AIPE_APPLICATION_TOPOLOGY_V1", "product_ref": product_ref,
                "applications": applications, "source_authority": dict(source_authority)}
    topology["topology_hash"] = topology_hash(topology)
    return {"status": "AUTO_PROMOTED", "application_topology": topology}


def fixed_portal_admin_machine_assumptions(source: str) -> list[Dict[str, Any]]:
    findings: list[Dict[str, Any]] = []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [{"code": "CORE_SOURCE_SYNTAX_ERROR"}]
    forbidden = {"portal", "portal-web", "admin", "admin-web", "api-server"}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        literals = {operand.value.lower() for operand in [node.left, *node.comparators]
                    if isinstance(operand, ast.Constant) and isinstance(operand.value, str)}
        if literals & forbidden:
            findings.append({"code": "FIXED_PORTAL_ADMIN_MACHINE_ASSUMPTION", "line": node.lineno})
    return findings
