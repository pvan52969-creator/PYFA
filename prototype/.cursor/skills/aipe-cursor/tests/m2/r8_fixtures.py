from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from aipe_vnext_m2.completion import execution_binding
from aipe_vnext_m2.governance import GuardrailEvaluator
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository
from aipe_vnext_m2.product.contracts import create_delta
from tests.m2.product_fixtures import authorization_for, candidate_content


DECISIONS = [{"decision_item_id": "HDI-1", "decision_semantic_hash": "1" * 64}]


def delta(base: Mapping[str, Any], delta_id: str, *, target: str | None = None, claims=None) -> dict[str, Any]:
    additions = []
    if target == "FULL_PRODUCT_CANDIDATE":
        additions = [
            {"collection": "pages", "entity": {"page_id": "APPLICATION_WORKSPACE", "human_label": "申请工作台", "aliases": [], "source_refs": []}},
            {"collection": "workflows", "entity": {"workflow_id": "APPLICATION_REVIEW", "human_label": "申请与评审主流程", "aliases": [], "source_refs": []}},
            {"collection": "exceptions", "entity": {"exception_id": "REVIEW_RETURNED", "human_label": "评审退回处理", "aliases": [], "source_refs": []}},
        ]
    transitions = {
        "INTENT_ACCEPTED": {"from": "FORMING", "to": "INTENT_ACCEPTED", "authorization": "SHADOW_TEST_ONLY"},
        "DIRECTION_ACCEPTED": {"from": "INTENT_ACCEPTED", "to": "DIRECTION_ACCEPTED", "authorization": "SHADOW_TEST_ONLY"},
        "FULL_PRODUCT_CANDIDATE": {"from": "DIRECTION_ACCEPTED", "to": "FULL_PRODUCT_CANDIDATE", "authorization": "SHADOW_TEST_ONLY"},
    }
    return create_delta({
        "delta_id": delta_id,
        "base_candidate_id": base["candidate_id"],
        "base_candidate_version": base["candidate_version"],
        "producer_identity": "R8_SYNTHETIC_COMPLETION_AGENT",
        "scope": {"whole_product_completion": True, "guardrail_claims": deepcopy(claims or [])},
        "additions": additions,
        "modifications": [],
        "removals": [],
        "decision_dependencies": [{"ref_id": "HDI-1", "ref_type": "ACCEPTED_DECISION"}],
        "assumption_dependencies": [{"ref_id": "ASM-1", "ref_type": "WORKING_ASSUMPTION"}],
        "capability_dependencies": [
            {"ref_id": "CAP-P-1", "ref_type": "PRODUCT_CAPABILITY_STATE"},
            {"ref_id": "CAP-E-1", "ref_type": "EXECUTION_CAPABILITY_STATE"},
        ],
        "authority_refs": [{"ref_id": "SRC-1", "ref_type": "SOURCE"}],
        "affected_entities": ["PRODUCT::WHOLE"],
        "expected_downstream_impact": ["HG-Q3_REVIEW_EVIDENCE_STALE"],
        "trace_refs": [{"ref_id": "TRACE::R8::SYNTHETIC", "ref_type": "TRACE"}],
        "rationale_summary": "在已接受方向内补全完整产品语义，供 Q3 整体评审。",
        **({"maturity_transition": transitions[target]} if target else {}),
    })


def repository(root: Path, *, fault_injector=None) -> tuple[CandidateRepository, dict[str, Any]]:
    repo = CandidateRepository(
        root,
        PathWritePolicy.create([root], [root.parent / "protected"]),
        fault_injector=fault_injector,
    )
    current = repo.create("CANDIDATE_TEST", {"fixture": True, "created_by": "R8_FIXTURE"}, candidate_content())
    from tests.m2.authority_lifecycle_fixtures import register
    trusted = register(repo, current)
    for name, target in (("R8_TO_INTENT", "INTENT_ACCEPTED"), ("R8_TO_DIRECTION", "DIRECTION_ACCEPTED")):
        proposed = delta(current, name, target=target)
        verdict, snapshot = authorization_for(current, proposed)
        CandidateCommitter(repo, trusted, allow_test_repository_binding=True).commit(proposed, verdict, snapshot)
        current = repo.read(current["candidate_id"])
    return repo, current


def completion_authorization(base: Mapping[str, Any], proposed: Mapping[str, Any]):
    verdict, snapshot = authorization_for(base, proposed)
    return verdict, snapshot


def binding(candidate: Mapping[str, Any], suffix: str = "CURRENT") -> dict[str, Any]:
    return execution_binding(
        binding_id=f"R8_ACTIVE_EXECUTION::{suffix}",
        candidate=candidate,
        decisions=DECISIONS,
        repository_identity="SHADOW_REPOSITORY::R8",
        lineage_identity=f"{candidate['candidate_id']}@{candidate['candidate_version']}",
    )


def projection() -> dict[str, Any]:
    return {
        "projection_id": "R8_Q3_HUMAN_PROJECTION",
        "product_goal": "让学生完成申请，并让评审者在明确权限、状态和异常下完成评审。",
        "users_and_responsibilities": ["学生提交申请", "评审者处理申请"],
        "major_areas": ["申请工作台", "评审工作台"],
        "main_journeys": ["提交申请 → 等待评审 → 查看结果"],
        "key_business_behavior": ["退回后允许修订再提交"],
        "states_and_exceptions": ["草稿、已提交、评审中、退回、完成"],
        "permissions_and_data_scope": ["学生只维护自己的申请；评审者只处理分配记录"],
        "major_unresolved_concerns": [],
    }


def reconciliation(material_conflict: bool = False) -> dict[str, Any]:
    entries = ([{"category": "SEMANTIC_CONFLICT", "semantic_impact": "MATERIAL"}] if material_conflict else [])
    return {
        "prototype_refs": ["R6::PROTOTYPE::SYNTHETIC", "R6::RECONCILIATION::SYNTHETIC"],
        "category_counts": {"SOLUTION_VARIATION": 1, "PROTOTYPE_ONLY": 1, "IMPLEMENTATION_DETAIL_ONLY": 1, "SEMANTIC_CONFLICT": len(entries)},
        "entries": entries,
    }
