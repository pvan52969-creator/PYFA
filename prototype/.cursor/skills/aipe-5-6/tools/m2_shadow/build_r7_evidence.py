#!/usr/bin/env python3
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import yaml

from aipe_vnext_m1.human.canonical_sources import CanonicalSourceRegistry
from aipe_vnext_m1.human.gate_projectors import GateProjector
from aipe_vnext_m2.gates import (
    GateReviewConsumer,
    ShadowGateTransitionRepository,
    compare_review_outputs,
    create_trusted_test_gate_evidence_context,
    initialize_shadow_runtime_gate_evidence_context,
)
from aipe_vnext_m2.gates.contracts import canonical_hash
from aipe_vnext_m2.gates.transition import make_shadow_decision


AIPE_ROOT = Path(__file__).resolve().parents[6]
R7_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = R7_ROOT / "evidence"
SHADOW = R7_ROOT / "shadow"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def synthetic_candidate(maturity: str) -> dict:
    value = {
        "candidate_id": f"R7_SYNTHETIC_{maturity}", "candidate_version": 1, "maturity": maturity,
        "intent": {"summary": "建设一个围绕申请与评审任务的统一服务产品。"},
        "scope": {"included": ["申请", "评审"]},
        "roles": {"R1": {"human_label": "申请人"}, "R2": {"human_label": "评审人"}},
        "actions": {"A1": {"human_label": "提交申请"}, "A2": {"human_label": "完成评审"}},
        "constraints": ["权限缺失时关闭访问"],
        "assumptions": [{"statement": "首版使用确定性测试数据"}],
        "major_intent": ["参与者能理解任务、进度和结果"],
        "human_attention": [{"attention_id": "ATTENTION::SYNTHETIC::INTENT", "machine_resolvable": False, "topic": "范围取舍"}],
        "decisions": [{"ref_id": "HDI-SYNTHETIC-SCOPE", "sha256": "1" * 64}],
    }
    value["candidate_hash"] = canonical_hash(value)
    return value


def main() -> None:
    r3 = AIPE_ROOT / "vnext-m2/implementation/M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1"
    r5 = AIPE_ROOT / "vnext-m2/implementation/M2-R5-HUMAN-REVIEW-PROJECTION-v0.1"
    r6_audit = AIPE_ROOT / "vnext-m2/exit-audits/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/evidence"
    candidate = load_json(r3 / "shadow/candidates/R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z/versions/00000004/candidate.json")
    manifest = load_json(r3 / "shadow/runs/SHADOW-R3-20260829T012500Z/input/shadow-input-manifest.json")
    context = load_json(r3 / "shadow/runs/SHADOW-R3-20260829T012500Z/context/global-context.json")
    decision_content = next(item["value"] for item in context["global"] if item["source_type"] == "ACCEPTED_DECISIONS")
    run = r5 / "shadow/projection-runs/PROJECTION-R5-20260830T080000Z"
    projection = yaml.safe_load((run / "human-review-projection.yaml").read_text(encoding="utf-8"))
    binding = load_json(r5 / "shadow/bindings/PROJECTION-R5-20260830T080000Z/r5-shadow-binding.json")
    projection["projection_hash"] = binding["projection_hash"]
    attention = yaml.safe_load((run / "human-attention-items.yaml").read_text(encoding="utf-8"))["items"]
    composition = load_json(r6_audit / "evidence-composition-binding.json")
    revalidation = load_json(AIPE_ROOT / "vnext-m2/implementation/M2-R6-GOAL-DIRECTED-PROTOTYPE-v0.1/evidence/r6-generic-scenario-corrective-06-revalidation.json")
    composition["runtime_validation"].update(revalidation["runtime_revalidation"])
    composition["historical_run"] = revalidation["historical_run"]
    reconciliation = load_json(r6_audit / "semantic-reconciliation.json")
    evidence_context = initialize_shadow_runtime_gate_evidence_context()
    packet = GateReviewConsumer.q2(
        candidate, projection=projection, projection_binding=binding,
        prototype_evidence=composition, reconciliation=reconciliation,
        attention_items=attention, accepted_decisions=manifest["accepted_decisions"],
        accepted_decision_content=decision_content,
        trusted_evidence_context=evidence_context,
        mode="SHADOW_REPLAY",
    )
    write_json(SHADOW / "gate-packets/SHADOW-HG-Q2-REAL-R7/review-packet.json", packet)

    m1_values = {
        "applications": list(candidate["applications"].values()),
        "product_roles": list(candidate["roles"].values()),
        "pages": list(candidate["pages"].values()),
        "navigation": list(candidate["navigation"].values()),
        "product_actions": list(candidate["actions"].values()),
        "human_decisions": decision_content,
    }
    legacy = GateProjector(CanonicalSourceRegistry.from_mapping(m1_values, "R7_REAL_SHADOW")).project("HG-Q2").structured()
    write_json(SHADOW / "dual-run/real-q2/m1-output.json", legacy)
    write_json(SHADOW / "dual-run/real-q2/m2-output.json", packet)
    comparison = compare_review_outputs(
        legacy, packet,
        major_intent_terms=("统一", "申请", "评审", "审批", "查询"),
        critical_concern_terms=("角色", "任务", "生命周期", "范围"),
    )
    write_json(SHADOW / "dual-run/real-q2/comparison.json", comparison)

    q1_candidate = synthetic_candidate("FORMING")
    q1_context = create_trusted_test_gate_evidence_context(
        evidence_context.r5_binding,
        evidence_context.r6_composition,
        [
            {"decision_item_id": item["ref_id"], "sha256": item["sha256"]}
            for item in q1_candidate["decisions"]
        ],
        test_runtime_id="R7_SYNTHETIC_Q1_EVIDENCE_BUILD",
    )
    q1_packet = GateReviewConsumer.q1(
        q1_candidate, trusted_evidence_context=q1_context, mode="SYNTHETIC_SHADOW"
    )
    q1_repo = ShadowGateTransitionRepository(
        q1_candidate, trusted_evidence_context=q1_context
    )
    q1_result = q1_repo.apply(q1_packet, make_shadow_decision(
        q1_packet, decision_id="R7-Q1-SYNTHETIC-ACCEPT", outcome="ACCEPT", decided_at="2026-08-31T00:00:00+08:00",
    ))
    write_json(SHADOW / "synthetic/q1/review-packet.json", q1_packet)
    write_json(SHADOW / "synthetic/q1/transition-result.json", q1_result)

    inventory = {
        "schema_version": "AIPE_M1_Q1_Q2_CONSUMER_INVENTORY_V1",
        "inventory_scope": "CURRENT_INSTALLED_M1_READ_ONLY",
        "source_root": "/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext",
        "source_version": "0.1.0-candidate.31.1-retry.1-corrective.1-metadata.1",
        "formal_gate_topology": ["HG-Q1", "HG-Q2", "HG-Q3", "HG-D1", "HG-D2"],
        "integration_finding": {
            "status": "PROJECTION_AND_FORMAL_GATE_PATHS_ARE_SEPARATE",
            "cutover_seam": "Replace Q1/Q2 review artifact producer; preserve gate persistence, response binding, audit and graph routing.",
        },
        "q1": {
            "required_sources": ["product_intent", "product_scope"],
            "projector": "aipe_vnext_m1.human.gate_projectors.GateProjector._project_hg_q1",
            "specialized_projection": "profiles.quick.product_intent.ProductIntentProjectionPolicy",
            "formal_node": "PRODUCT_SCOPE_ACCEPTANCE/HG-Q1",
        },
        "q2": {
            "required_sources": ["applications", "product_roles", "pages"],
            "projector": "aipe_vnext_m1.human.gate_projectors.GateProjector._project_hg_q2",
            "composition": "HumanSemanticAggregator.aggregate_q2 + HGQ2CanonicalDesignBaselineIntegrityGate",
            "formal_node": "DESIGN_CALIBRATION_ACCEPTANCE/HG-Q2",
            "temporal_semantics": "M1 Q2 accepts deterministic design baseline before Full Prototype generation",
        },
        "preserved_governance": ["HumanGateManager", "HumanResponseProcessor", "commit journal", "five-gate graph topology"],
        "excluded_future_authority": ["expected page set", "expected action set", "placement", "carrier", "fixed human wording", "M1 prototype composition"],
    }
    write_json(EVIDENCE / "m1-q1-q2-consumer-inventory.json", inventory)
    mapping = {
        "schema_version": "AIPE_M2_Q1_Q2_CONSUMER_MAP_V1",
        "mappings": [
            ["M1 product intent projection", "M2 Candidate intent/scope + shared Gate Packet Q1 mode"],
            ["M1 fact/human projection", "Accepted R5 Human Review Projection"],
            ["M1 deterministic prototype", "Accepted R6 evidence composition + current Runtime revalidation"],
            ["M1 expected composition", "NO_REPLACEMENT_AS_PRODUCT_AUTHORITY"],
            ["M1 Human gate identity/provenance", "PRESERVE"],
            ["M1 Q2 deterministic baseline authority", "M2 Candidate + Accepted Decisions; R5/R6 remain non-authoritative"],
        ],
        "real_sources": {
            "candidate": str(r3 / "shadow/candidates/R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z/versions/00000004/candidate.json"),
            "r5_projection": str(run / "human-review-projection.yaml"),
            "r6_composition": str(r6_audit / "evidence-composition-binding.json"),
            "accepted_decision_count": len(manifest["accepted_decisions"]),
        },
    }
    write_json(EVIDENCE / "m2-q1-q2-consumer-map.json", mapping)
    write_json(EVIDENCE / "real-shadow-q2-validation.json", {
        "status": "PASS" if packet["readiness"] == "READY_FOR_REVIEW" and not packet["transition_allowed"] else "FAIL",
        "packet_hash": packet["packet_hash"], "candidate_hash": candidate["candidate_hash"],
        "execution_mode": packet["mode"],
        "evidence_trust_domain": packet["trace_anchors"]["evidence_trust_domain"],
        "readiness": packet["readiness"],
        "transition_allowed": packet["transition_allowed"],
        "accepted_decision_count": len(packet["decision_refs"]), "real_human_gate_decision_recorded": False,
        "formal_gate_activation_performed": False, "packet_status": "SHADOW_DRAFT_NOT_ACTIVE_READY_FOR_REVIEW",
    })


if __name__ == "__main__":
    main()
