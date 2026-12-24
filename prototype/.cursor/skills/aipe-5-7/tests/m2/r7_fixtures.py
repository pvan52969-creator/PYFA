from __future__ import annotations

from copy import deepcopy

from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.evidence import create_trusted_test_gate_evidence_context


def candidate(maturity: str = "FORMING") -> dict:
    value = {
        "schema_version": "AIPE_PRODUCT_CANDIDATE_V1",
        "candidate_id": "R7_SYNTHETIC_CANDIDATE",
        "candidate_version": 1,
        "maturity": maturity,
        "intent": {"summary": "建设一个帮助学生提交申请并让评审者完成评审的统一服务产品。"},
        "scope": {"included": ["申请", "评审"], "excluded": ["生产部署"]},
        "roles": {
            "ROLE::STUDENT": {"human_label": "学生"},
            "ROLE::REVIEWER": {"human_label": "评审者"},
        },
        "actions": {
            "ACTION::APPLY": {"human_label": "提交申请"},
            "ACTION::REVIEW": {"human_label": "完成评审"},
        },
        "constraints": ["权限缺失时关闭访问"],
        "assumptions": [{"statement": "首版使用测试数据"}],
        "major_intent": ["让参与者理解任务、进度与结果"],
        "human_attention": [
            {"attention_id": "ATTENTION::INTENT", "topic": "范围取舍", "machine_resolvable": False},
            {"attention_id": "ATTENTION::SCHEMA", "topic": "schema 修复", "machine_resolvable": True},
        ],
        "decisions": [
            {"ref_id": "HDI-SCOPE", "ref_type": "ACCEPTED_DECISION", "sha256": "1" * 64},
            {"ref_id": "HDI-ROLE", "ref_type": "ACCEPTED_DECISION", "sha256": "2" * 64},
        ],
    }
    value["candidate_hash"] = canonical_hash(value)
    return value


def q2_inputs(subject: dict) -> tuple[dict, dict, dict, dict, list[dict], object]:
    decision_refs = sorted(item["ref_id"] for item in subject["decisions"])
    projection = {
        "executive_summary": "产品按申请与评审任务组织，并以明确状态连接处理过程。",
        "sections": [
            {"section_id": "S1_PRODUCT_DIRECTION", "title": "方向", "statements": []},
            {"section_id": "S2_ACCEPTED_BOUNDARIES", "title": "边界", "statements": []},
            {"section_id": "S3_MAJOR_PRODUCT_CONCERNS", "title": "关注", "statements": []},
        ],
    }
    projection_hash = canonical_hash(projection)
    projection["projection_hash"] = projection_hash
    binding = {
        "activation_state": "NOT_ACTIVE",
        "authority_level": "DERIVED_NON_AUTHORITATIVE_HUMAN_PROJECTION",
        "binding_id": "M2_R5_HUMAN_REVIEW_PROJECTION_SHADOW_BINDING::PROJECTION::R5::SYNTHETIC",
        "candidate_hash": subject["candidate_hash"],
        "candidate_identity": f"{subject['candidate_id']}@{subject['candidate_version']}",
        "critic_run_id": "CRITIC::R4::SYNTHETIC",
        "decision_set_hash": canonical_hash(decision_refs),
        "finding_set_hash": "3" * 64,
        "lifecycle": "DRAFT",
        "projection_hash": projection_hash,
        "projection_run_id": "PROJECTION::R5::SYNTHETIC",
        "r5_tree_hash": "4" * 64,
        "schema_version": "AIPE_M2_R5_HUMAN_REVIEW_PROJECTION_SHADOW_BINDING_V1",
        "support_index_hash": "5" * 64,
    }
    binding["binding_hash"] = canonical_hash(binding)
    accepted_prototype = {
        "accepted_decision_refs": [f"DECISION::{ref}" for ref in decision_refs],
        "activation": "NOT_ACTIVE",
        "authority": "NON_AUTHORITATIVE_EVIDENCE_BINDING",
        "candidate_ref": {
            "candidate_hash": subject["candidate_hash"],
            "candidate_id": subject["candidate_id"],
            "candidate_identity": f"{subject['candidate_id']}@{subject['candidate_version']}",
            "candidate_version": subject["candidate_version"],
        },
        "current_runtime_tree": "6" * 64,
        "effects": {"candidate_mutated": False, "decision_created": False, "gate_executed": False},
        "historical_run_classification": "INVALID_DIAGNOSTIC_ONLY",
        "host_evidence": {"external_run_id": "SYNTHETIC-R6"},
        "immutable_artifact": {"file_count": 1, "tree_hash": "7" * 64},
        "runtime_validation": {
            "browser_validation_hash": "8" * 64,
            "manifest_hash": "9" * 64,
            "reconciliation_hash": "a" * 64,
            "trace_hash": "b" * 64,
        },
        "schema_version": "AIPE_M2_R6_EXIT_AUDIT_EVIDENCE_COMPOSITION_V1",
        "state": "AUDIT_DERIVED",
    }
    accepted_prototype["binding_hash"] = canonical_hash(accepted_prototype)
    evidence_context = create_trusted_test_gate_evidence_context(
        binding,
        accepted_prototype,
        [
            {"decision_item_id": item["ref_id"], "sha256": item["sha256"]}
            for item in subject["decisions"]
        ],
        test_runtime_id=f"R7_FIXTURE::{subject['candidate_id']}::{subject['maturity']}",
    )
    prototype = deepcopy(accepted_prototype)
    prototype["runtime_validation"].update({"status": "PASS", "surface_total": 3})
    prototype["historical_run"] = {"prototype_run_id": "PROTOTYPE::R6::SYNTHETIC"}
    reconciliation = {
        "category_counts": {
            "SOLUTION_VARIATION": 2,
            "PROTOTYPE_ONLY": 1,
            "IMPLEMENTATION_DETAIL_ONLY": 1,
            "SEMANTIC_CONFLICT": 0,
        },
        "entries": [],
    }
    attention = [{
        "attention_id": "ATTENTION::DIRECTION",
        "topic": "任务组织方向",
        "current_agent_recommendation": "任务优先",
        "machine_resolvable": False,
    }]
    return projection, binding, prototype, reconciliation, attention, evidence_context


def q1_context(subject: dict):
    """Explicit TEST_RUNTIME context for isolated SYNTHETIC_SHADOW Q1 tests."""
    return q2_inputs(subject)[-1]


def changed(value: dict, **updates) -> dict:
    result = deepcopy(value)
    result.update(updates)
    return result
