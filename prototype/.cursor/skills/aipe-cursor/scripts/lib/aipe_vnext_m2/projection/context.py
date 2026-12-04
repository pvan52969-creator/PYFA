"""Build the accepted-input-only source registry for R5 projection."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Mapping, Sequence

from aipe_vnext_m2.product.contracts import validate_candidate_artifact

from .contracts import ProjectionContractError, canonical_hash
from .support import build_projection_support_index


_ENTITY_COLLECTIONS = (
    "roles", "applications", "business_objects", "capabilities", "journeys", "workflows",
    "pages", "page_responsibilities", "navigation", "actions", "fields", "exceptions", "solution_choices",
)


def _entities(value: Any) -> list[tuple[str, dict[str, Any]]]:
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


def _reject_r4_1(paths: Sequence[str | Path]) -> None:
    for path in paths:
        normalized = str(path).replace("\\", "/").upper()
        if "M2-R4.1-" in normalized or "/R4.1/" in normalized:
            raise ProjectionContractError("R4.1 experimental artifact cannot be an accepted R5 input")


def build_projection_context(
    *, candidate_value: Mapping[str, Any], goal: Mapping[str, Any], scope: Sequence[Any],
    accepted_decisions: Sequence[Mapping[str, Any]], finding_set: Mapping[str, Any],
    authority_snapshot_ref: Mapping[str, Any], important_assumptions: Sequence[Mapping[str, Any]] = (),
    capability_context: Mapping[str, Any] | None = None, source_paths: Sequence[str | Path] = (),
) -> dict[str, Any]:
    _reject_r4_1(source_paths)
    candidate = validate_candidate_artifact(candidate_value)
    if not isinstance(goal.get("statement"), str) or not goal["statement"].strip():
        raise ProjectionContractError("Projection Goal missing")
    candidate_identity = f"{candidate['candidate_id']}@{candidate['candidate_version']}"
    finding_copy = copy.deepcopy(dict(finding_set))
    expected_finding_hash = finding_copy.pop("finding_set_hash", None)
    if expected_finding_hash and canonical_hash(finding_copy) != expected_finding_hash:
        raise ProjectionContractError("Finding Set hash mismatch")
    if (
        finding_set.get("candidate_id") != candidate["candidate_id"]
        or finding_set.get("candidate_version") != candidate["candidate_version"]
        or finding_set.get("candidate_hash") != candidate["candidate_hash"]
    ):
        raise ProjectionContractError("Finding Set Candidate mismatch")
    catalog: dict[str, dict[str, Any]] = {
        "GOAL::ACCEPTED_R3": {"source_type": "GOAL", "content": copy.deepcopy(dict(goal)), "materiality": "CRITICAL"},
        "INTENT::ACCEPTED_R3": {"source_type": "INTENT", "content": {"scope": copy.deepcopy(list(scope)), "intent": copy.deepcopy(candidate.get("intent", {}))}, "materiality": "CRITICAL"},
        "AUTHORITY::R3_SNAPSHOT": {"source_type": "AUTHORITY", "content": copy.deepcopy(dict(authority_snapshot_ref)), "materiality": "REFERENCE"},
    }
    if capability_context:
        catalog["CAPABILITY::ACCEPTED_CONTEXT"] = {
            "source_type": "CAPABILITY",
            "content": copy.deepcopy(dict(capability_context)),
            "materiality": "REFERENCE",
        }
    decision_refs = []
    for decision in accepted_decisions:
        identity = str(decision.get("id") or decision.get("decision_item_id") or decision.get("ref_id") or "")
        if not identity:
            raise ProjectionContractError("Accepted Decision identity missing")
        ref = f"DECISION::{identity}"
        catalog[ref] = {"source_type": "DECISION", "content": copy.deepcopy(dict(decision)), "materiality": "MAJOR"}
        decision_refs.append(ref)
    entity_refs: dict[str, list[str]] = {}
    for collection in _ENTITY_COLLECTIONS:
        entity_refs[collection] = []
        for identity, entity in _entities(candidate.get(collection, {})):
            ref = f"CANDIDATE::{collection}::{identity}"
            catalog[ref] = {"source_type": "CANDIDATE", "content": entity, "collection": collection, "materiality": "DETAIL"}
            entity_refs[collection].append(ref)
    severe_finding_refs = []
    all_finding_refs = []
    for finding in finding_set.get("findings", []):
        identity = str(finding.get("finding_id") or "")
        if not identity:
            raise ProjectionContractError("Finding identity missing")
        ref = f"FINDING::{identity}"
        catalog[ref] = {"source_type": "FINDING", "content": copy.deepcopy(dict(finding)), "materiality": str(finding.get("severity", "MODERATE"))}
        all_finding_refs.append(ref)
        if finding.get("severity") in {"CRITICAL", "MAJOR"}:
            severe_finding_refs.append(ref)
    assumption_refs = []
    decision_gap_refs = []
    for assumption in important_assumptions:
        identity = str(assumption.get("id") or assumption.get("ref_id") or "")
        if not identity:
            raise ProjectionContractError("Assumption identity missing")
        ref = f"ASSUMPTION::{identity}"
        catalog[ref] = {"source_type": "ASSUMPTION", "content": copy.deepcopy(dict(assumption)), "materiality": "MAJOR"}
        assumption_refs.append(ref)
        if assumption.get("decision_gap") is True:
            decision_gap_refs.append(ref)
    expected_recall = {
        "goal": ["GOAL::ACCEPTED_R3"],
        "core_actors": entity_refs["roles"],
        "core_journeys": entity_refs["journeys"],
        "major_product_structure": entity_refs["applications"] + entity_refs["pages"] + entity_refs["workflows"],
        "accepted_decisions": decision_refs,
        "critical_major_findings": severe_finding_refs,
        "decision_gaps": decision_gap_refs,
    }
    support_index = build_projection_support_index(catalog)
    package = {
        "schema_version": "AIPE_M2_HUMAN_REVIEW_PROJECTION_CONTEXT_V1",
        "mode": "QUICK",
        "candidate_ref": {"candidate_id": candidate["candidate_id"], "candidate_version": candidate["candidate_version"], "candidate_hash": candidate["candidate_hash"], "candidate_identity": candidate_identity},
        "source_catalog": catalog,
        "projection_support_index": support_index,
        "expected_recall": expected_recall,
        "all_finding_refs": all_finding_refs,
        "assumption_refs": assumption_refs,
        "capability_context": copy.deepcopy(dict(capability_context or {})),
        "projection_principles": ["HUMAN_ATTENTION_FIRST", "CHINESE_FIRST", "PRODUCT_DIRECTION_REVIEW", "TRACE_BACKED", "NO_CANDIDATE_MUTATION"],
        "excluded_inputs": ["R4.1_REVISION_DISPOSITION", "R4.1_REVISION_PLAN", "R4.1_REVISER_ATTEMPT", "R4.1_FAILED_HOST_OUTPUT"],
    }
    package["input_package_hash"] = canonical_hash(package)
    return package
