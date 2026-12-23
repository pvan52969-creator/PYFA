from __future__ import annotations

import copy
from typing import Any, Mapping

from aipe_vnext_m2.governance import create_authority_snapshot
from aipe_vnext_m2.product.contracts import create_candidate, create_delta


def candidate() -> dict[str, Any]:
    content = {
        "intent": {"summary": "Synthetic R2 hard-governance fixture"},
        "scope": {"included": ["SHADOW_TEST_ONLY"]},
        "roles": [], "business_objects": [], "capabilities": [], "journeys": [], "workflows": [],
        "lifecycles": [], "permissions": [], "data_scopes": [], "applications": [], "navigation": [],
        "pages": [], "page_responsibilities": [], "actions": [], "fields": [], "exceptions": [],
        "solution_choices": [],
        "decisions": [{"ref_id": "DECISION::ACCEPTED", "ref_type": "ACCEPTED_DECISION"}],
        "assumptions": [], "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": "SOURCE::ACTIVE", "ref_type": "SOURCE"}],
        "product_capability_refs": [{"ref_id": "CAP::PRODUCT", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "execution_capability_refs": [],
    }
    return create_candidate("R2_TEST_CANDIDATE", {"fixture": True}, content)


def delta(base: Mapping[str, Any], claims: list[Mapping[str, Any]] | None = None, *, delta_id: str = "R2_TEST_DELTA") -> dict[str, Any]:
    return create_delta({
        "delta_id": delta_id,
        "base_candidate_id": base["candidate_id"],
        "base_candidate_version": base["candidate_version"],
        "producer_identity": "SYNTHETIC_R2_TEST",
        "scope": {"collections": ["pages"], "guardrail_claims": copy.deepcopy(claims or [])},
        "additions": [], "modifications": [], "removals": [],
        "decision_dependencies": [{"ref_id": "DECISION::ACCEPTED", "ref_type": "ACCEPTED_DECISION"}],
        "assumption_dependencies": [],
        "capability_dependencies": [{"ref_id": "CAP::PRODUCT", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "authority_refs": [{"ref_id": "SOURCE::ACTIVE", "ref_type": "SOURCE"}],
        "affected_entities": ["PAGE::SYNTHETIC"],
        "expected_downstream_impact": ["SHADOW_ONLY"],
        "trace_refs": [{"ref_id": "TRACE::R2", "ref_type": "TRACE"}],
        "rationale_summary": "Synthetic fixture; no private reasoning.",
    })


def base_facts() -> list[dict[str, Any]]:
    return [
        fact("FACT::SOURCE", "SOURCE", "SOURCE::ACTIVE", entity_type="SOURCE"),
        fact("FACT::DECISION", "DECISION", "DECISION::ACCEPTED", decision_status="ACCEPTED"),
        fact("FACT::CAP_PRODUCT", "CAPABILITY", "CAP::PRODUCT", capability_status="ESTABLISHED"),
    ]


def fact(fact_id: str, responsibility: str, subject_ref: str, **values: Any) -> dict[str, Any]:
    result = {"fact_id": fact_id, "responsibility": responsibility, "subject_ref": subject_ref,
              "authority_ref": f"AUTH::{fact_id}", "status": "ACTIVE", "effect": "ALLOW"}
    result.update(values)
    return result


def snapshot(base: Mapping[str, Any], facts: list[Mapping[str, Any]] | None = None, **overrides: Any) -> dict[str, Any]:
    value = {
        "snapshot_id": "R2_AUTHORITY_SNAPSHOT",
        "snapshot_version": "1",
        "candidate_id": base["candidate_id"],
        "candidate_version": base["candidate_version"],
        "policy_identity": "AIPE_M2_R2_MACHINE_GUARDRAIL",
        "policy_version": "1.0.0",
        "facts": copy.deepcopy(facts if facts is not None else base_facts()),
    }
    value.update(overrides)
    return create_authority_snapshot(value)
