"""Whole-product-first context construction for R4 Critic Hosts."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from aipe_vnext_m2.product.contracts import validate_candidate_artifact

from .contracts import REVIEW_DIMENSIONS, CriticContractError, canonical_hash


_COLLECTION_TYPES = {
    "roles": "CANDIDATE_ROLE",
    "applications": "CANDIDATE_APPLICATION",
    "business_objects": "CANDIDATE_BUSINESS_OBJECT",
    "capabilities": "CANDIDATE_CAPABILITY",
    "journeys": "CANDIDATE_JOURNEY",
    "workflows": "CANDIDATE_WORKFLOW",
    "pages": "CANDIDATE_PAGE",
    "page_responsibilities": "CANDIDATE_PAGE_RESPONSIBILITY",
    "navigation": "CANDIDATE_NAVIGATION",
    "actions": "CANDIDATE_ACTION",
    "fields": "CANDIDATE_FIELD",
    "exceptions": "CANDIDATE_EXCEPTION",
    "solution_choices": "CANDIDATE_SOLUTION_CHOICE",
}


def _entity_ref(collection: str, identity: str) -> str:
    return f"CANDIDATE::{collection}::{identity}"


def _mapping_entities(value: Any) -> list[tuple[str, Mapping[str, Any]]]:
    if isinstance(value, Mapping):
        return [(str(key), copy.deepcopy(dict(item))) for key, item in value.items() if isinstance(item, Mapping)]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        result = []
        for item in value:
            if not isinstance(item, Mapping):
                continue
            identity = next((str(v) for k, v in item.items() if str(k).endswith("_id")), "")
            if identity:
                result.append((identity, copy.deepcopy(dict(item))))
        return result
    return []


def build_critic_context(
    *,
    candidate_value: Mapping[str, Any],
    goal: Mapping[str, Any],
    scope: Sequence[Any],
    accepted_decisions: Sequence[Mapping[str, Any]],
    authority_snapshot_ref: Mapping[str, Any],
    lineage_summary: Sequence[Mapping[str, Any]],
    capability_context: Mapping[str, Any],
) -> dict[str, Any]:
    candidate = validate_candidate_artifact(candidate_value)
    if not isinstance(goal.get("statement"), str) or not goal["statement"].strip():
        raise CriticContractError("Critic Goal missing")
    evidence_catalog: dict[str, dict[str, Any]] = {
        "GOAL::ACCEPTED_R3": {"ref_id": "GOAL::ACCEPTED_R3", "ref_type": "GOAL"},
        "INTENT::ACCEPTED_R3": {"ref_id": "INTENT::ACCEPTED_R3", "ref_type": "PRODUCT_INTENT"},
        "TRACE::CANDIDATE_LINEAGE": {"ref_id": "TRACE::CANDIDATE_LINEAGE", "ref_type": "CANDIDATE_LINEAGE"},
        "AUTHORITY::R3_SNAPSHOT": {"ref_id": "AUTHORITY::R3_SNAPSHOT", "ref_type": "AUTHORITY_SNAPSHOT"},
    }
    for decision in accepted_decisions:
        identity = str(decision.get("id") or decision.get("decision_item_id") or "")
        if identity:
            evidence_catalog[f"DECISION::{identity}"] = {"ref_id": f"DECISION::{identity}", "ref_type": "ACCEPTED_DECISION"}
    candidate_model: dict[str, Any] = {}
    for collection, ref_type in _COLLECTION_TYPES.items():
        entities = _mapping_entities(candidate.get(collection, {}))
        candidate_model[collection] = [dict(value) for _, value in entities]
        for identity, _ in entities:
            ref = _entity_ref(collection, identity)
            evidence_catalog[ref] = {"ref_id": ref, "ref_type": ref_type}
    whole_product_model = {
        "goal": copy.deepcopy(dict(goal)),
        "scope": copy.deepcopy(list(scope)),
        "accepted_decisions": copy.deepcopy(list(accepted_decisions)),
        "candidate_identity": f"{candidate['candidate_id']}@{candidate['candidate_version']}",
        "candidate_hash": candidate["candidate_hash"],
        "candidate_maturity": candidate["maturity"],
        "product_structure": candidate_model,
        "lineage_summary": copy.deepcopy(list(lineage_summary)),
        "capability_context": copy.deepcopy(dict(capability_context)),
    }
    package = {
        "schema_version": "AIPE_M2_PRODUCT_CRITIC_CONTEXT_V1",
        "review_order": [
            "UNDERSTAND_GOAL", "UNDERSTAND_ACTORS", "UNDERSTAND_PRODUCT_STRUCTURE",
            "UNDERSTAND_MAIN_JOURNEYS", "UNDERSTAND_PAGES_AND_RESPONSIBILITIES",
            "UNDERSTAND_WORKFLOWS", "REVIEW_CROSS_CUTTING_COHERENCE", "PRODUCE_FINDINGS",
        ],
        "whole_product_first": True,
        "whole_product_model": whole_product_model,
        "authority_snapshot_ref": copy.deepcopy(dict(authority_snapshot_ref)),
        "review_dimensions": list(REVIEW_DIMENSIONS),
        "principles": ["GOAL_ALIGNMENT", "ACTOR_TASK_COHERENCE", "USER_USEFULNESS", "WORKFLOW_COMPLETENESS", "CROSS_PAGE_COHERENCE", "PURPOSEFUL_SIMPLICITY"],
        "forbidden_quality_authorities": ["EXPECTED_PAGE_SET", "EXPECTED_ACTION_SET", "PLACEMENT_EXPECTATION", "CARRIER_EXPECTATION", "FIXED_WORDING", "AVAILABLE_FIELD_UNION", "APPLICABLE_AS_MUST_DISPLAY"],
        "output_boundary": "OPEN_NON_AUTHORITATIVE_REVIEW_FINDINGS_ONLY",
        "evidence_catalog": evidence_catalog,
    }
    package["context_hash"] = canonical_hash(package)
    return package
