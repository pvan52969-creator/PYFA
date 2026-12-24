from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from typing import Any, Dict, Mapping, Sequence


TASK_TYPES = {
    "DISCOVER", "SEARCH", "BROWSE", "VIEW_DETAIL", "TRACK_STATUS", "SUBMIT_APPLICATION",
    "EDIT", "MANAGE", "REVIEW", "APPROVE", "REJECT", "PUBLISH", "CONFIGURE",
    "QUERY_DATA", "AUDIT", "MAINTAIN_MASTER_DATA", "PROCESS_TASK", "ACCESS_SERVICE",
}
INTERACTION_MODES = {
    "READ_ONLY", "READ_WITH_NAVIGATION", "FORM_SUBMISSION", "RECORD_MANAGEMENT",
    "REVIEW_PROCESSING", "CONFIGURATION", "DATA_QUERY", "AUDIT_TRACE",
}
MUTABILITY = {"NONE", "FORM_ONLY", "CARRIER_ONLY", "INLINE", "PAGE_AND_CARRIER"}
EDITABLE_SCOPE_MAP = {
    "NONE": "NONE", "FORM": "FORM_ONLY", "CARRIER_ONLY": "CARRIER_ONLY",
    "EXPLICIT_INLINE_EDIT": "INLINE", "PAGE_AND_CARRIER": "PAGE_AND_CARRIER",
}

ARCHETYPE_TASKS = {
    "SEARCH_AND_DISCOVERY": {"DISCOVER", "SEARCH", "BROWSE", "VIEW_DETAIL"},
    "ENTITY_DIRECTORY": {"SEARCH", "BROWSE", "VIEW_DETAIL"},
    "CONTENT_DISCOVERY": {"DISCOVER", "BROWSE", "VIEW_DETAIL"},
    "CONTENT_FEED": {"BROWSE", "VIEW_DETAIL"},
    "PERSONAL_WORKSPACE": {"VIEW_DETAIL", "TRACK_STATUS", "PROCESS_TASK"},
    "APPLICATION_CENTER": {"TRACK_STATUS", "VIEW_DETAIL", "SUBMIT_APPLICATION"},
    "APPLICATION_LIST": {"TRACK_STATUS", "VIEW_DETAIL", "EDIT"},
    "APPLICATION_FORM": {"SUBMIT_APPLICATION", "EDIT"},
    "REVIEW_QUEUE": {"REVIEW", "APPROVE", "REJECT", "PROCESS_TASK", "SEARCH"},
    "REVIEW_WORKBENCH": {"REVIEW", "PROCESS_TASK", "QUERY_DATA", "SEARCH"},
    "MANAGEMENT_LIST": {"MANAGE", "SEARCH", "EDIT", "REVIEW", "PROCESS_TASK", "QUERY_DATA"},
    "MANAGEMENT_CRUD": {"MANAGE", "EDIT", "SEARCH"},
    "GENERIC_MANAGEMENT_CRUD": {"MANAGE", "EDIT", "SEARCH"},
    "DATA_QUERY": {"QUERY_DATA", "SEARCH"},
    "MASTER_DATA_DIRECTORY": {"MAINTAIN_MASTER_DATA", "SEARCH", "VIEW_DETAIL"},
    "HISTORY_LIST": {"SEARCH", "AUDIT", "VIEW_DETAIL", "QUERY_DATA"},
    "AUDIT_LOG": {"AUDIT", "QUERY_DATA", "VIEW_DETAIL", "SEARCH"},
    "DETAIL": {"VIEW_DETAIL"},
    "SERVICE_PORTAL": {"ACCESS_SERVICE", "DISCOVER", "BROWSE"},
    "SERVICE_ENTRY_PAGE": {"ACCESS_SERVICE", "VIEW_DETAIL"},
    "CONFIGURATION_PAGE": {"CONFIGURE", "MANAGE"},
}
READ_TASKS = {"DISCOVER", "SEARCH", "BROWSE", "VIEW_DETAIL", "TRACK_STATUS", "QUERY_DATA", "AUDIT", "ACCESS_SERVICE"}
MUTATING_TASKS = {"SUBMIT_APPLICATION", "EDIT", "MANAGE", "REVIEW", "APPROVE", "REJECT", "PUBLISH", "CONFIGURE", "MAINTAIN_MASTER_DATA", "PROCESS_TASK"}
REVIEW_TASKS = {"REVIEW", "APPROVE", "REJECT", "PROCESS_TASK"}
MUTATING_ACTIONS = {"CREATE", "EDIT", "DELETE", "REVIEW", "APPROVE", "REJECT", "RETURN", "PUBLISH", "PROCESS", "SUBMIT", "CONFIGURE"}
REVIEW_ACTIONS = {"REVIEW", "APPROVE", "REJECT", "RETURN", "PROCESS", "PUBLISH"}
PLACEHOLDER_VARIANT_IDS = {"_", "ROLE", "VARIANT", "1", "2"}


def _finding(code: str, **detail: Any) -> Dict[str, Any]:
    return {"code": code, "severity": "HARD_FAIL", **detail}


def semantic_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def page_semantic_key(application_ref: str, page_ref: str) -> str:
    if not application_ref or not page_ref:
        raise ValueError("PAGE_SEMANTIC_KEY_CONTEXT_INCOMPLETE")
    return f"{application_ref}::{page_ref}"


def _application_ref(page: Mapping[str, Any]) -> str:
    """Canonical identity with a bounded candidate.18 legacy recovery adapter."""
    return str(page.get("application_ref") or page.get("application") or "")


def canonical_role_variant_id(role_ref: str, canonical_role_id: str | None = None) -> str:
    authority = str(canonical_role_id or role_ref).strip()
    if not authority:
        raise ValueError("ROLE_VARIANT_ROLE_MISSING")
    normalized = unicodedata.normalize("NFKC", authority).upper()
    ascii_part = re.sub(r"[^A-Z0-9]+", "_", normalized).strip("_")
    if not ascii_part:
        ascii_part = "U" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12].upper()
    elif ascii_part != normalized or canonical_role_id is None:
        suffix = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:8].upper()
        ascii_part = f"{ascii_part}_{suffix}" if ascii_part else f"U{suffix}"
    return f"ROLE_VARIANT_{ascii_part}"


def normalize_task(task: Mapping[str, Any]) -> Dict[str, Any]:
    primary = task.get("primary_task_type") or task.get("task_type")
    secondary = list(task.get("secondary_task_types", ()))
    if isinstance(primary, list):
        values = [str(item) for item in primary]
        primary, secondary = (values[0] if values else None), values[1:]
    actors = list(task.get("actor_role_refs", ()))
    if not actors and task.get("role_ref"):
        actors = [str(task["role_ref"])]
    return {
        "task_id": task.get("task_id"), "actor_role_refs": actors,
        "primary_task_type": primary, "secondary_task_types": secondary,
        "target_object_refs": list(task.get("target_object_refs", ())),
        "task_goal": task.get("task_goal"), "expected_outcome": task.get("expected_outcome"),
        "interaction_mode": task.get("interaction_mode"), "mutability": task.get("mutability"),
        "authority_refs": list(task.get("authority_refs", ())), "source_provenance": task.get("source_provenance"),
    }


def validate_primary_user_task(task: Mapping[str, Any]) -> list[Dict[str, Any]]:
    value = normalize_task(task)
    findings = []
    for field in ("task_id", "actor_role_refs", "primary_task_type", "target_object_refs", "task_goal",
                  "expected_outcome", "interaction_mode", "mutability", "authority_refs", "source_provenance"):
        if not value.get(field):
            findings.append(_finding("PRIMARY_USER_TASK_STRUCTURED_FIELD_MISSING", field=field))
    task_types = [value.get("primary_task_type"), *value.get("secondary_task_types", ())]
    for task_type in filter(None, task_types):
        if task_type not in TASK_TYPES:
            findings.append(_finding("PRIMARY_USER_TASK_TYPE_INVALID", task_type=task_type))
    if value.get("interaction_mode") not in INTERACTION_MODES:
        findings.append(_finding("PRIMARY_USER_TASK_INTERACTION_MODE_INVALID"))
    if value.get("mutability") not in MUTABILITY:
        findings.append(_finding("PRIMARY_USER_TASK_MUTABILITY_INVALID"))
    if value.get("source_provenance") == "PRODUCT_ASSUMPTION":
        findings.append(_finding("PRIMARY_USER_TASK_PRODUCT_ASSUMPTION_REQUIRES_HUMAN_DECISION"))
    return findings


def _action_semantic(action: Any) -> str | None:
    if isinstance(action, Mapping):
        explicit = action.get("semantic_type") or action.get("task_type") or action.get("action_type")
        if explicit:
            return str(explicit).upper()
        action = action.get("action_ref")
    ref = str(action or "").upper()
    tokens = re.split(r"[^A-Z0-9]+", ref)
    for semantic in sorted(MUTATING_ACTIONS | {"QUERY", "SEARCH", "VIEW_DETAIL", "EXPORT", "IMPORT", "BATCH"}, key=len, reverse=True):
        if semantic in tokens:
            return semantic
    return None


def validate_role_variants(page: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings = []
    variants = list(page.get("role_variants", ()))
    applicable = set(page.get("applicable_roles", ()))
    ids = [str(item.get("variant_id", "")).strip() for item in variants]
    roles = [str(item.get("role_ref", "")).strip() for item in variants]
    for index, variant in enumerate(variants):
        variant_id, role_ref = ids[index], roles[index]
        if not variant_id:
            findings.append(_finding("EMPTY_ROLE_VARIANT_ID", variant_index=index))
        if variant_id.upper() in PLACEHOLDER_VARIANT_IDS:
            findings.append(_finding("PLACEHOLDER_ROLE_VARIANT_ID", variant_id=variant_id, variant_index=index))
        if not role_ref:
            findings.append(_finding("VARIANT_WITHOUT_ROLE", variant_id=variant_id))
        elif role_ref not in applicable:
            findings.append(_finding("VARIANT_ROLE_NOT_APPLICABLE", variant_id=variant_id, role_ref=role_ref))
        expected = canonical_role_variant_id(role_ref, variant.get("canonical_role_id")) if role_ref else None
        if expected and variant_id and variant_id != expected:
            findings.append(_finding("UNSTABLE_OR_NON_CANONICAL_VARIANT_ID", variant_id=variant_id, expected=expected))
        required_refs = ("task_variant_ref", "query_projection_ref", "result_projection_ref", "list_projection_ref", "source_authority")
        if any(not variant.get(field) for field in required_refs):
            findings.append(_finding("VARIANT_PROJECTION_MISSING", variant_id=variant_id))
    for variant_id, count in Counter(ids).items():
        if variant_id and count > 1:
            findings.append(_finding("DUPLICATE_ROLE_VARIANT_ID", variant_id=variant_id, count=count))
    for role_ref, count in Counter(roles).items():
        if role_ref and count > 1:
            findings.append(_finding("DUPLICATE_EQUIVALENT_ROLE_VARIANT", role_ref=role_ref, count=count))
    projection_owners: dict[str, set[str]] = defaultdict(set)
    for variant in variants:
        if variant.get("explicit_shared_projection"):
            continue
        for field in ("task_variant_ref", "query_projection_ref", "result_projection_ref", "list_projection_ref"):
            if variant.get(field):
                projection_owners[f"{field}:{variant[field]}"].add(str(variant.get("role_ref")))
    for projection, owners in projection_owners.items():
        if len(owners) > 1:
            findings.append(_finding("VARIANT_PROJECTION_COLLISION", projection=projection, roles=sorted(owners)))
    return findings


def validate_page_semantic_coherence(page: Mapping[str, Any]) -> list[Dict[str, Any]]:
    findings = validate_primary_user_task(page.get("primary_user_task", {}))
    task = normalize_task(page.get("primary_user_task", {}))
    page_ref = page.get("page_ref") or page.get("page_id")
    try:
        expected_key = page_semantic_key(_application_ref(page), str(page_ref or ""))
        if page.get("page_semantic_key") != expected_key:
            findings.append(_finding("PAGE_SEMANTIC_KEY_INVALID", expected=expected_key))
    except ValueError:
        findings.append(_finding("PAGE_SEMANTIC_KEY_CONTEXT_INCOMPLETE"))

    actors, applicable = set(task["actor_role_refs"]), set(page.get("applicable_roles", ()))
    if actors - applicable:
        findings.append(_finding("PRIMARY_USER_TASK_ROLE_MISMATCH", actors=sorted(actors), applicable_roles=sorted(applicable)))
    primary_type = task.get("primary_task_type")
    compatible = ARCHETYPE_TASKS.get(str(page.get("experience_archetype")), set())
    if primary_type and primary_type not in compatible:
        findings.append(_finding("PRIMARY_USER_TASK_ARCHETYPE_MISMATCH", primary_task_type=primary_type,
                                 archetype=page.get("experience_archetype")))
    objects = set(task.get("target_object_refs", ()))
    page_objects = set(page.get("primary_business_object_refs", ())) | set(page.get("supporting_business_object_refs", ()))
    if objects and not objects <= page_objects:
        findings.append(_finding("PRIMARY_USER_TASK_OBJECT_MISMATCH", target_objects=sorted(objects), page_objects=sorted(page_objects)))

    action_values = list(page.get("action_semantics", ())) or list(page.get("primary_actions", ())) + list(page.get("secondary_actions", ()))
    action_types = {item for item in (_action_semantic(action) for action in action_values) if item}
    task_types = {primary_type, *task.get("secondary_task_types", ())} - {None}
    if task_types and task_types <= READ_TASKS and action_types & MUTATING_ACTIONS:
        findings.append(_finding("PRIMARY_USER_TASK_ACTION_MISMATCH", task_types=sorted(task_types), actions=sorted(action_types)))
    if task_types & REVIEW_TASKS and not action_types & REVIEW_ACTIONS:
        findings.append(_finding("PRIMARY_USER_TASK_REVIEW_CAPABILITY_MISSING", task_types=sorted(task_types)))

    expected_mutability = EDITABLE_SCOPE_MAP.get(str(page.get("editable_scope")))
    if task.get("mutability") and expected_mutability and task["mutability"] != expected_mutability:
        findings.append(_finding("PRIMARY_USER_TASK_MUTABILITY_MISMATCH", task_mutability=task["mutability"], editable_scope=page.get("editable_scope")))
    if page.get("experience_archetype") == "APPLICATION_FORM" and page.get("editable_scope") == "NONE":
        findings.append(_finding("APPLICATION_FORM_WITHOUT_EDITABLE_SCOPE"))
    if page.get("experience_archetype") == "SEARCH_AND_DISCOVERY" and page.get("editable_scope") != "NONE":
        findings.append(_finding("DISCOVERY_WITH_EDITABLE_PAGE_SCOPE"))
    if task_types & REVIEW_TASKS and page.get("editable_scope") == "CARRIER_ONLY":
        carriers = list(page.get("carrier_bindings", ()))
        if action_types & REVIEW_ACTIONS and not carriers and not page.get("row_actions_reach_target_route"):
            findings.append(_finding("REVIEW_TASK_CARRIER_TRACE_MISSING"))
    findings.extend(validate_role_variants(page))
    return [{**item, "page_ref": page_ref, "application_ref": _application_ref(page), "route": page.get("route_ref")} for item in findings]


class PageExperienceSemanticCoherenceGate:
    gate_id = "MG-HG-Q2-PAGE-EXPERIENCE-SEMANTIC-INTEGRITY"

    def evaluate(self, pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = [finding for page in pages for finding in validate_page_semantic_coherence(page)]
        codes = [item["code"] for item in findings]
        counts = {
            "canonical_page_experiences": len(pages),
            "task_surface_mismatch": codes.count("PRIMARY_USER_TASK_SURFACE_MISMATCH"),
            "task_role_mismatch": codes.count("PRIMARY_USER_TASK_ROLE_MISMATCH"),
            "task_archetype_mismatch": codes.count("PRIMARY_USER_TASK_ARCHETYPE_MISMATCH"),
            "task_action_mismatch": codes.count("PRIMARY_USER_TASK_ACTION_MISMATCH"),
            "task_editable_scope_mismatch": codes.count("PRIMARY_USER_TASK_MUTABILITY_MISMATCH") + codes.count("APPLICATION_FORM_WITHOUT_EDITABLE_SCOPE") + codes.count("DISCOVERY_WITH_EDITABLE_PAGE_SCOPE"),
            "role_variant_count": sum(len(page.get("role_variants", ())) for page in pages),
            "empty_variant_id": codes.count("EMPTY_ROLE_VARIANT_ID"),
            "placeholder_variant_id": codes.count("PLACEHOLDER_ROLE_VARIANT_ID"),
            "duplicate_variant_id": codes.count("DUPLICATE_ROLE_VARIANT_ID"),
            "variant_role_mismatch": codes.count("VARIANT_ROLE_NOT_APPLICABLE"),
            "variant_projection_collision": codes.count("VARIANT_PROJECTION_COLLISION"),
        }
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS", "counts": counts, "findings": findings}


class CrossApplicationPageSemanticIsolationGate:
    gate_id = "MG-CROSS-APPLICATION-SEMANTIC-ISOLATION"

    def evaluate(self, pages: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        findings = []
        by_route: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for page in pages:
            by_route[str(page.get("route_ref"))].append(page)
        pairs = 0
        for route, values in by_route.items():
            for index, left in enumerate(values):
                for right in values[index + 1:]:
                    if _application_ref(left) == _application_ref(right):
                        continue
                    pairs += 1
                    comparisons = (
                        ("page_ref", "SAME_PATH_SAME_PAGE_REF_CROSS_APPLICATION"),
                        ("experience_ref", "SAME_PATH_SAME_EXPERIENCE_REF_CROSS_APPLICATION"),
                        ("primary_user_task", "SAME_PATH_TASK_PROJECTION_LEAKAGE"),
                        ("role_variants", "SAME_PATH_ROLE_VARIANT_LEAKAGE"),
                        ("action_semantics", "SAME_PATH_ACTION_PROJECTION_LEAKAGE"),
                    )
                    for field, code in comparisons:
                        if left.get(field) and semantic_hash(left.get(field)) == semantic_hash(right.get(field)):
                            findings.append(_finding(code, route=route, application_refs=[_application_ref(left), _application_ref(right)]))
                    left_task = normalize_task(left.get("primary_user_task", {}))
                    right_task = normalize_task(right.get("primary_user_task", {}))
                    if left_task.get("task_goal") and left_task.get("task_goal") == right_task.get("task_goal"):
                        findings.append(_finding(
                            "SAME_PATH_TASK_GOAL_LEAKAGE",
                            route=route,
                            application_refs=[_application_ref(left), _application_ref(right)],
                        ))
                    if left.get("page_semantic_key") == right.get("page_semantic_key"):
                        findings.append(_finding("PAGE_SEMANTIC_KEY_COLLISION", route=route))
        return {"gate_id": self.gate_id, "status": "FAIL" if findings else "PASS",
                "counts": {"same_path_cross_application_pairs": pairs, "semantic_leakage_pairs": len(findings)}, "findings": findings}


# candidate.18 compatibility alias. New authority and gates use Application.
CrossSurfacePageSemanticIsolationGate = CrossApplicationPageSemanticIsolationGate
