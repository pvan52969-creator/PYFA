from __future__ import annotations

import copy
from typing import Any, Dict, Mapping

from aipe_vnext_m2.governance import GuardrailEvaluator, create_authority_snapshot


def candidate_content() -> Dict[str, Any]:
    from tests.m2.authority_lifecycle_fixtures import assumption_reference
    return {
        "intent": {"summary": "合成测试产品"},
        "scope": {"included": ["TEST_ONLY"]},
        "roles": [{"role_id": "STUDENT", "human_label": "学生", "aliases": ["Learner"], "source_refs": []}],
        "business_objects": [], "capabilities": [], "journeys": [], "workflows": [], "lifecycles": [],
        "permissions": [], "data_scopes": [], "applications": [], "navigation": [], "pages": [],
        "page_responsibilities": [], "actions": [], "fields": [], "exceptions": [], "solution_choices": [],
        "decisions": [{"ref_id": "HDI-1", "ref_type": "ACCEPTED_DECISION"}],
        "assumptions": [assumption_reference()],
        "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": "SRC-1", "ref_type": "SOURCE"}],
        "product_capability_refs": [{"ref_id": "CAP-P-1", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "execution_capability_refs": [{"ref_id": "CAP-E-1", "ref_type": "EXECUTION_CAPABILITY_STATE"}],
    }


def delta(delta_id: str = "DELTA_1", base_version: int = 1) -> Dict[str, Any]:
    return {
        "delta_id": delta_id,
        "base_candidate_id": "CANDIDATE_TEST",
        "base_candidate_version": base_version,
        "producer_identity": "SYNTHETIC_PRODUCER_FIXTURE",
        "scope": {"collections": ["pages"]},
        "additions": [{"collection": "pages", "entity": {
            "page_id": "UGLY_PAGE", "human_label": "很丑但合法的页面", "aliases": [], "source_refs": []
        }}],
        "modifications": [], "removals": [],
        "decision_dependencies": [{"ref_id": "HDI-1", "ref_type": "ACCEPTED_DECISION"}],
        "assumption_dependencies": [{"ref_id": "ASM-1", "ref_type": "WORKING_ASSUMPTION"}],
        "capability_dependencies": [
            {"ref_id": "CAP-P-1", "ref_type": "PRODUCT_CAPABILITY_STATE"},
            {"ref_id": "CAP-E-1", "ref_type": "EXECUTION_CAPABILITY_STATE"},
        ],
        "authority_refs": [{"ref_id": "SRC-1", "ref_type": "SOURCE"}],
        "affected_entities": ["PAGE::UGLY_PAGE"],
        "expected_downstream_impact": ["SHADOW_VIEW_STALE"],
        "trace_refs": [{"ref_id": "TRACE-1", "ref_type": "TRACE"}],
        "rationale_summary": "结构合法的合成变更；不包含推理过程。",
    }


def verdict_for(created_delta: Dict[str, Any], verdict: str = "PASS") -> Dict[str, Any]:
    return {
        "verdict_ref": f"SYNTHETIC::{verdict}::{created_delta['delta_id']}",
        "verdict": verdict,
        "delta_id": created_delta["delta_id"],
        "delta_hash": created_delta["delta_hash"],
        "base_candidate_id": created_delta["base_candidate_id"],
        "base_candidate_version": created_delta["base_candidate_version"],
        "shadow_execution_id": "SHADOW::R1::TEST",
    }


def authorization_for(
    base_candidate: Mapping[str, Any],
    created_delta: Mapping[str, Any],
    verdict: str = "PASS",
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    facts = [
        _fact("FACT::SOURCE", "SOURCE", "SRC-1", entity_type="SOURCE"),
        _fact("FACT::DECISION", "DECISION", "HDI-1", decision_status="ACCEPTED"),
        _fact("FACT::PRODUCT_CAP", "CAPABILITY", "CAP-P-1", capability_status="ESTABLISHED"),
        _fact(
            "FACT::EXECUTION_CAP",
            "CAPABILITY",
            "CAP-E-1",
            capability_status="IMPLEMENTATION_AVAILABLE",
        ),
    ]
    if created_delta.get("maturity_transition") is not None:
        facts.append(_fact(
            "FACT::MATURITY",
            "CANDIDATE_STATE",
            str(created_delta["delta_id"]),
            allowed_maturities=[created_delta["maturity_transition"]["to"]],
        ))
    snapshot = create_authority_snapshot({
        "snapshot_id": f"AUTHORITY::{created_delta['delta_id']}",
        "snapshot_version": "1",
        "candidate_id": base_candidate["candidate_id"],
        "candidate_version": base_candidate["candidate_version"],
        "facts": facts,
    })
    from tests.m2.authority_lifecycle_fixtures import prepare
    binding = prepare(base_candidate, created_delta, snapshot)
    result = GuardrailEvaluator(repository_binding=binding, allow_test_repository_binding=binding is not None).evaluate(base_candidate, created_delta, snapshot).to_dict()
    if verdict != "PASS":
        result = copy.deepcopy(result)
        result["verdict"] = verdict
    return result, snapshot


def _fact(fact_id: str, responsibility: str, subject_ref: str, **values: Any) -> Dict[str, Any]:
    result = {
        "fact_id": fact_id,
        "responsibility": responsibility,
        "subject_ref": subject_ref,
        "authority_ref": f"AUTH::{fact_id}",
        "status": "ACTIVE",
        "effect": "ALLOW",
    }
    result.update(values)
    return result
