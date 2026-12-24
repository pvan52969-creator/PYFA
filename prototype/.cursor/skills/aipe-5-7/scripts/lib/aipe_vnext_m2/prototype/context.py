"""Build the R6 Host context without promoting review context to Product truth."""

from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from .contracts import PrototypeContractError, canonical_hash


_CANDIDATE_COLLECTIONS = (
    "applications", "roles", "capabilities", "business_objects", "navigation", "pages",
    "page_responsibilities", "journeys", "workflows", "actions", "fields", "lifecycles",
    "permissions", "data_scopes", "solution_choices", "exceptions",
)


def _check_paths(source_paths: Sequence[str]) -> None:
    for raw in source_paths:
        normalized = str(raw).replace("\\", "/").lower()
        if "m2-r4.1-critic-guided-revision" in normalized or "/r4.1/" in normalized:
            raise PrototypeContractError("R4_1_EXPERIMENTAL_INPUT_FORBIDDEN")


def build_prototype_context(
    *, candidate_value: Mapping[str, Any], goal: Mapping[str, Any], scope: Sequence[Any],
    accepted_decisions: Sequence[Mapping[str, Any]], authority_context: Mapping[str, Any],
    r4_review_context: Mapping[str, Any] | None = None, r5_review_context: Mapping[str, Any] | None = None,
    design_context: Sequence[Mapping[str, Any]] = (), source_paths: Sequence[str] = (), q3_runtime=None,
) -> dict[str, Any]:
    if candidate_value.get("metadata", {}).get("lifecycle_policy") == "Q4_ENABLED":
        if q3_runtime is None or q3_runtime.repository.read(q3_runtime.candidate_id) != dict(candidate_value):
            raise PrototypeContractError("VALID_Q3_ACCEPTANCE_REQUIRED")
        q3_runtime.require_q3_acceptance()
    _check_paths(source_paths)
    candidate = copy.deepcopy(dict(candidate_value))
    required_identity = {
        "candidate_id": candidate.get("candidate_id"), "candidate_version": candidate.get("candidate_version"),
        "candidate_hash": candidate.get("candidate_hash"),
        "candidate_identity": f"{candidate.get('candidate_id')}@{candidate.get('candidate_version')}",
    }
    if not all(required_identity.values()):
        raise PrototypeContractError("CANDIDATE_IDENTITY_INCOMPLETE")
    catalog: dict[str, dict[str, Any]] = {
        "GOAL::ACCEPTED": {"authority_class": "ACCEPTED_PRODUCT_SEMANTIC", "value": copy.deepcopy(dict(goal))},
        "SCOPE::ACCEPTED": {"authority_class": "ACCEPTED_PRODUCT_SEMANTIC", "value": copy.deepcopy(list(scope))},
        "INTENT::ACCEPTED": {"authority_class": "ACCEPTED_PRODUCT_SEMANTIC", "value": copy.deepcopy(candidate.get("intent", {}))},
    }
    for decision in accepted_decisions:
        ref = str(decision.get("decision_id") or decision.get("ref_id") or decision.get("id") or decision.get("decision_item_id") or "")
        if not ref:
            raise PrototypeContractError("ACCEPTED_DECISION_ID_MISSING")
        catalog[f"DECISION::{ref}"] = {"authority_class": "ACCEPTED_DECISION", "value": copy.deepcopy(dict(decision))}
    for collection in _CANDIDATE_COLLECTIONS:
        values = candidate.get(collection, {})
        if isinstance(values, Mapping):
            for key, value in values.items():
                catalog[f"CANDIDATE::{collection}::{key}"] = {"authority_class": "ACCEPTED_PRODUCT_CANDIDATE", "value": copy.deepcopy(value)}
    catalog["AUTHORITY::CONTEXT"] = {"authority_class": "ACCEPTED_AUTHORITY_CONTEXT", "value": copy.deepcopy(dict(authority_context))}
    review = {
        "r4": {"authority_class": "NON_AUTHORITATIVE_REVIEW_CONTEXT", "value": copy.deepcopy(dict(r4_review_context or {}))},
        "r5": {"authority_class": "NON_AUTHORITATIVE_REVIEW_CONTEXT", "value": copy.deepcopy(dict(r5_review_context or {}))},
    }
    catalog["REVIEW::R4::FINDING_SET"] = review["r4"]
    catalog["REVIEW::R5::PROJECTION_AND_ATTENTION"] = review["r5"]
    designs = []
    for item in design_context:
        value = copy.deepcopy(dict(item))
        value["authority_class"] = "DESIGN_CONTEXT_ONLY"
        designs.append(value)
    return {
        "schema_version": "AIPE_M2_R6_PROTOTYPE_CONTEXT_V1",
        "product_semantics": {
            "candidate": candidate, "goal": copy.deepcopy(dict(goal)), "scope": copy.deepcopy(list(scope)),
            "accepted_decisions": copy.deepcopy(list(accepted_decisions)), "authority_context": copy.deepcopy(dict(authority_context)),
        },
        "review_context": review, "design_context": designs, "source_catalog": catalog,
        "candidate_ref": required_identity,
        "boundaries": {
            "prototype_is_product_authority": False, "candidate_mutation_allowed": False,
            "accepted_decision_creation_allowed": False, "authority_change_allowed": False,
            "r4_1_semantic_input_allowed": False, "fixture_authority": "PROTOTYPE_FIXTURE_ONLY",
        },
        "context_hash": canonical_hash({"candidate": candidate, "goal": goal, "scope": list(scope), "decisions": list(accepted_decisions), "authority": authority_context, "review": review, "design": designs}),
    }
