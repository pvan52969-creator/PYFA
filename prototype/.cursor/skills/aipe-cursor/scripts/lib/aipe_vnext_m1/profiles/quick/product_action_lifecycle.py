from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from typing import Any, Dict, Mapping, Sequence


STATE_KINDS = {
    "BUSINESS_LIFECYCLE_STATE", "EXECUTION_GUARD", "CAPABILITY_PREDICATE",
    "PERMISSION_PREDICATE", "DATA_SCOPE_PREDICATE", "OUTCOME_MARKER",
    "PAGE_RUNTIME_STATE", "FORM_FLOW_STATE", "SESSION_FLOW_STATE", "PLACEHOLDER", "UNKNOWN",
}
STATE_DEPENDENCIES = {
    "STATE_INDEPENDENT", "BUSINESS_RECORD_STATE_DEPENDENT", "FORM_FLOW_STATE_DEPENDENT",
    "SESSION_FLOW_STATE_DEPENDENT", "PARENT_OBJECT_STATE_DEPENDENT", "CONTEXT_PREDICATE_ONLY", "UNRESOLVED",
}
TRANSITION_KINDS = {
    "TRUE_BUSINESS_STATE_TRANSITION", "STATE_PRESERVING_COMMAND", "STATE_INDEPENDENT_ACTION",
    "FORM_FLOW_TRANSITION", "SESSION_FLOW_TRANSITION", "OUTCOME_ONLY", "INVALID_PLACEHOLDER_TRANSITION", "UNRESOLVED",
}
ATOMICITY_CLASSES = {
    "ATOMIC_VALID", "SEMANTIC_ALIAS", "EXACT_DUPLICATE", "REQUIREMENT_FRAGMENT", "COMPOSITE_ACTION",
    "GENERIC_PLACEHOLDER_ACTION", "PROJECTION_ONLY_ACTION", "UNRESOLVED",
}

TOKEN_KIND = {
    "ACTION_AVAILABLE": "PLACEHOLDER",
    "ROLE_PERMISSION_AND_DATA_SCOPE_MATCH": "CAPABILITY_PREDICATE",
    "ROLE_PERMISSION_DATA_SCOPE_AND_STATE_MATCH": "CAPABILITY_PREDICATE",
    "ROLE_PERMISSION_DATA_SCOPE_MATCH": "CAPABILITY_PREDICATE",
    "ROLE_PERMISSION_MATCH": "PERMISSION_PREDICATE",
    "PERMISSION_MATCH": "PERMISSION_PREDICATE",
    "DATA_SCOPE_MATCH": "DATA_SCOPE_PREDICATE",
    "OWN": "DATA_SCOPE_PREDICATE",
    "AUTHORIZED_SCOPE": "DATA_SCOPE_PREDICATE",
    "READ_ONLY": "CAPABILITY_PREDICATE",
    "LOADING": "PAGE_RUNTIME_STATE", "SUCCESS": "PAGE_RUNTIME_STATE", "EMPTY": "PAGE_RUNTIME_STATE",
    "ERROR": "PAGE_RUNTIME_STATE", "PERMISSION_DENIED": "PAGE_RUNTIME_STATE",
    "COMPLETED_ACTION": "OUTCOME_MARKER", "UPDATED": "OUTCOME_MARKER", "REVIEWED": "OUTCOME_MARKER",
    "IMPORTED": "OUTCOME_MARKER", "EXPORTED": "OUTCOME_MARKER", "UNCHANGED": "OUTCOME_MARKER",
}
STATE_INDEPENDENT_EFFECTS = {"READ_ONLY", "NAVIGATION", "EXPORT_DATA"}
STATE_MUTATING_EFFECTS = {"STATE_TRANSITION", "REVIEW_DECISION"}


def _values(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return sorted({str(item) for item in value})


def classify_state_token(token: Any, authority: Mapping[str, Any] | None = None) -> str:
    value = str(token or "").strip().upper()
    if not value:
        return "UNKNOWN"
    # Contamination rules outrank callers: these tokens cannot be promoted by convenience flags.
    if value in TOKEN_KIND:
        return TOKEN_KIND[value]
    if value.endswith("_MATCH") and "DATA_SCOPE" in value:
        return "CAPABILITY_PREDICATE" if "ROLE" in value or "PERMISSION" in value else "DATA_SCOPE_PREDICATE"
    if value.endswith("_MATCH") and "PERMISSION" in value:
        return "PERMISSION_PREDICATE"
    authority = authority or {}
    declared = authority.get("state_semantic_kind")
    if declared == "BUSINESS_LIFECYCLE_STATE" and _values(authority.get("authority_refs")):
        return declared
    if declared in STATE_KINDS:
        return str(declared)
    return "UNKNOWN"


def classify_transition(transition: Mapping[str, Any], state_authority: Mapping[str, Mapping[str, Any]] | None = None) -> Dict[str, Any]:
    authorities = state_authority or {}
    pre, post = transition.get("pre_state"), transition.get("post_state")
    pre_kind = classify_state_token(pre, authorities.get(str(pre), {}))
    post_kind = classify_state_token(post, authorities.get(str(post), {}))
    effects = set(_values(transition.get("effect_types")))
    if transition.get("flow_kind") == "FORM":
        kind = "FORM_FLOW_TRANSITION"
    elif transition.get("flow_kind") == "SESSION":
        kind = "SESSION_FLOW_TRANSITION"
    elif pre_kind in {"PLACEHOLDER", "EXECUTION_GUARD", "CAPABILITY_PREDICATE", "PERMISSION_PREDICATE", "DATA_SCOPE_PREDICATE", "PAGE_RUNTIME_STATE"}:
        kind = "INVALID_PLACEHOLDER_TRANSITION"
    elif post_kind == "OUTCOME_MARKER":
        kind = "OUTCOME_ONLY" if pre_kind != "BUSINESS_LIFECYCLE_STATE" else "INVALID_PLACEHOLDER_TRANSITION"
    elif pre_kind == post_kind == "BUSINESS_LIFECYCLE_STATE":
        kind = "STATE_PRESERVING_COMMAND" if str(pre) == str(post) or transition.get("state_preserving") else "TRUE_BUSINESS_STATE_TRANSITION"
    elif effects and effects.issubset(STATE_INDEPENDENT_EFFECTS):
        kind = "STATE_INDEPENDENT_ACTION"
    else:
        kind = "UNRESOLVED"
    return {
        "transition_ref": transition.get("transition_ref") or transition.get("transition_id"),
        "action_ref": transition.get("action_ref") or transition.get("action_id"),
        "raw_pre_state": pre, "raw_post_state": post, "pre_state_semantic_kind": pre_kind,
        "post_state_semantic_kind": post_kind, "transition_semantic_kind": kind,
        "status": "VALID" if kind in {"TRUE_BUSINESS_STATE_TRANSITION", "STATE_PRESERVING_COMMAND", "STATE_INDEPENDENT_ACTION", "FORM_FLOW_TRANSITION", "SESSION_FLOW_TRANSITION", "OUTCOME_ONLY"} else "GAP",
    }


def classify_action(action: Mapping[str, Any], transitions: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
    effects = set(_values(action.get("effect_types") or action.get("effect_type")))
    authority_refs = _values(action.get("authority_refs") or action.get("source_refs") or action.get("provenance_refs"))
    classified = [classify_transition(item, action.get("state_authority")) for item in transitions]
    explicit = action.get("state_dependency")
    if explicit in STATE_DEPENDENCIES and authority_refs:
        dependency = str(explicit)
    elif effects and effects.issubset(STATE_INDEPENDENT_EFFECTS) and authority_refs:
        dependency = "STATE_INDEPENDENT"
    elif effects.intersection(STATE_MUTATING_EFFECTS) and any(item["transition_semantic_kind"] in {"TRUE_BUSINESS_STATE_TRANSITION", "STATE_PRESERVING_COMMAND"} for item in classified):
        dependency = "BUSINESS_RECORD_STATE_DEPENDENT"
    elif effects and effects.issubset({"IMPORT_DATA", "CONFIGURATION", "FIELD_MUTATION", "RELATIONSHIP_MUTATION", "CREATE_RECORD", "DELETE_OR_ARCHIVE"}) and authority_refs:
        dependency = "CONTEXT_PREDICATE_ONLY"
    else:
        dependency = "UNRESOLVED"
    transition_kind = classified[0]["transition_semantic_kind"] if len(classified) == 1 else (
        "STATE_INDEPENDENT_ACTION" if dependency == "STATE_INDEPENDENT" and not classified else "UNRESOLVED"
    )
    gaps = []
    if dependency == "UNRESOLVED": gaps.append("PRODUCT_ACTION_STATE_DEPENDENCY_GAP")
    if any(item["transition_semantic_kind"] == "INVALID_PLACEHOLDER_TRANSITION" for item in classified): gaps.append("PRODUCT_ACTION_ALLOWED_FROM_STATE_SEMANTIC_GAP")
    if effects.intersection(STATE_MUTATING_EFFECTS) and not any(item["transition_semantic_kind"] in {"TRUE_BUSINESS_STATE_TRANSITION", "STATE_PRESERVING_COMMAND"} for item in classified): gaps.append("PRODUCT_ACTION_EFFECT_SEMANTIC_CONFLICT")
    if dependency == "STATE_INDEPENDENT" and classified and any(item["transition_semantic_kind"] != "STATE_INDEPENDENT_ACTION" for item in classified): gaps.append("STATE_TRANSITION_EFFECT_FALSE_POSITIVE_CANDIDATE")
    return {
        "action_ref": action.get("action_ref") or action.get("action_id"),
        "feature_ref": action.get("feature_ref") or action.get("feature_id"),
        "business_object_refs": _values(action.get("business_object_refs")), "effect_types": sorted(effects),
        "state_dependency": dependency, "transition_semantic_kind": transition_kind,
        "authority_refs": authority_refs, "gap_classifications": sorted(set(gaps)),
        "resolution_status": "VALID" if not gaps else "UNRESOLVED",
    }


def action_semantic_signature(action: Mapping[str, Any]) -> str | None:
    source = _values(action.get("source_requirement_refs") or action.get("provenance_refs"))
    effect = _values(action.get("effect_types") or action.get("effect_type"))
    objects = _values(action.get("business_object_refs"))
    actors = _values(action.get("actor_refs") or action.get("actor_or_subject") or action.get("required_roles"))
    if not (source and effect and objects and actors):
        return None
    payload = {"feature": action.get("feature_ref") or action.get("feature_id"), "objects": objects, "actors": actors,
               "effect": effect, "preconditions": _values(action.get("precondition_signature") or action.get("preconditions")),
               "result": _values(action.get("result_signature") or action.get("resulting_state")), "source": source}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def classify_atomicity(actions: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    groups: dict[str, list[str]] = defaultdict(list)
    for action in actions:
        signature = action_semantic_signature(action)
        if signature:
            groups[signature].append(str(action.get("action_ref") or action.get("action_id")))
    result = []
    for action in sorted(actions, key=lambda item: str(item.get("action_ref") or item.get("action_id"))):
        ref = str(action.get("action_ref") or action.get("action_id")); signature = action_semantic_signature(action)
        duplicates = sorted(item for item in groups.get(signature or "", []) if item != ref)
        explicit = action.get("atomicity_class")
        if explicit in ATOMICITY_CLASSES and _values(action.get("authority_refs")):
            atomicity = str(explicit)
        elif action.get("independent_effect") is False:
            atomicity = "REQUIREMENT_FRAGMENT"
        elif len(_values(action.get("atomic_step_refs"))) > 1 and not action.get("source_declares_atomic"):
            atomicity = "COMPOSITE_ACTION"
        elif duplicates:
            atomicity = "EXACT_DUPLICATE"
        elif signature:
            atomicity = "ATOMIC_VALID"
        else:
            atomicity = "UNRESOLVED"
        result.append({"action_ref": ref, "feature_ref": action.get("feature_ref") or action.get("feature_id"),
                       "atomicity_class": atomicity, "duplicate_candidate_refs": duplicates,
                       "effect_signature": signature, "status": "VALID" if atomicity == "ATOMIC_VALID" else "GAP"})
    return result


def semantic_impact(changed_action_ref: str, change_types: Sequence[str]) -> Dict[str, Any]:
    changes = set(change_types)
    effect_sensitive = bool(changes.intersection({"EFFECT", "STATE_DEPENDENCY", "TRANSITION", "ATOMICITY", "SUPERSESSION"}))
    placement_sensitive = bool(changes.intersection({"EFFECT", "ATOMICITY", "SUPERSESSION", "VARIANT_APPLICABILITY"}))
    affected = {
        "effect_authority": effect_sensitive, "execution_path": effect_sensitive, "target_scope": placement_sensitive,
        "placement": placement_sensitive, "carrier": bool(changes.intersection({"ATOMICITY", "SUPERSESSION", "VARIANT_APPLICABILITY"})),
        "applicability": bool(changes), "visibility": bool(changes), "registry": bool(changes), "hg_q2": bool(changes),
    }
    return {"changed_action_ref": changed_action_ref, "change_types": sorted(changes), "affected": affected,
            "invalidation_reason": "UPSTREAM_PRODUCT_ACTION_SEMANTIC_CHANGED", "rebuild_required": [key for key, value in affected.items() if value]}


class ProductActionLifecycleIntegrityGate:
    gate_ref = "MG-PRODUCT-ACTION-LIFECYCLE-AND-APPLICABILITY-SEMANTIC-INTEGRITY"

    def evaluate(self, actions: Sequence[Mapping[str, Any]], transitions: Sequence[Mapping[str, Any]], atomicity: Sequence[Mapping[str, Any]] = (), variants: Sequence[Mapping[str, Any]] = ()) -> Dict[str, Any]:
        action_results = [classify_action(action, [item for item in transitions if (item.get("action_ref") or item.get("action_id")) == (action.get("action_ref") or action.get("action_id"))]) for action in actions]
        transition_results = [classify_transition(item) for item in transitions]
        findings = []
        for item in action_results:
            findings.extend({"code": code, "action_ref": item["action_ref"]} for code in item["gap_classifications"])
        findings.extend({"code": "INVALID_PLACEHOLDER_TRANSITION", "transition_ref": item["transition_ref"]} for item in transition_results if item["transition_semantic_kind"] == "INVALID_PLACEHOLDER_TRANSITION")
        findings.extend({"code": "UNRESOLVED_ACTION_ATOMICITY", "action_ref": item.get("action_ref")} for item in atomicity if item.get("atomicity_class") != "ATOMIC_VALID")
        findings.extend({"code": "VARIANT_APPLICABILITY_UNRESOLVED", "action_ref": item.get("action_ref")} for item in variants if item.get("status") != "VALID")
        counts = Counter(item["code"] for item in findings)
        return {"gate_ref": self.gate_ref, "status": "FAIL" if findings else "PASS", "findings": findings,
                "metrics": {"product_actions": len(actions), "state_transitions": len(transitions), "findings": len(findings), **dict(sorted(counts.items()))},
                "downstream": {"candidate21": "INVALIDATE_WHERE_PRODUCT_SEMANTIC_CORRECTED", "candidate22": "TARGETED_RECOMPUTE_IF_EFFECT_OR_SCOPE_SENSITIVE", "candidate23": "RERUN_REQUIRED"}}
