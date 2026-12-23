#!/usr/bin/env python3
from __future__ import annotations

from copy import deepcopy
from dataclasses import FrozenInstanceError
import argparse
import json
from pathlib import Path
from typing import Any, Callable, Mapping

from aipe_vnext_m2.gates import (
    GateReviewConsumer,
    ShadowGateTransitionRepository,
    TransitionRejected,
    initialize_shadow_runtime_gate_evidence_context,
)
from aipe_vnext_m2.gates.contracts import bind_packet, canonical_hash
from aipe_vnext_m2.gates.evidence import (
    create_trusted_test_gate_evidence_context,
    validate_trusted_gate_evidence_context,
)
from aipe_vnext_m2.gates.transition import make_shadow_decision


R7_ROOT = Path(__file__).resolve().parents[3]
OUT = R7_ROOT / "evidence/trust-domain-independent-51-case-results.json"
NOW = "2026-08-31T19:00:00+08:00"


def candidate(maturity: str) -> dict[str, Any]:
    value = {
        "candidate_id": "R7-TD-INDEPENDENT",
        "candidate_version": 1,
        "maturity": maturity,
        "intent": {"summary": "建设申请与评审协作产品。"},
        "scope": {"included": ["申请", "评审"]},
        "roles": {"APPLICANT": {"human_label": "申请人"}, "REVIEWER": {"human_label": "评审人"}},
        "actions": {"SUBMIT": {"human_label": "提交申请"}, "REVIEW": {"human_label": "完成评审"}},
        "constraints": ["不完整证据失败关闭"],
        "assumptions": [{"statement": "只使用隔离状态"}],
        "major_intent": ["明确目标与工作方向"],
        "human_attention": [],
        "decisions": [
            {"ref_id": "HDI-TD-SCOPE", "sha256": "1" * 64},
            {"ref_id": "HDI-TD-ROLE", "sha256": "2" * 64},
        ],
    }
    value["candidate_hash"] = canonical_hash(value)
    return value


def rebind(value: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(value))
    result.pop("binding_hash", None)
    result["binding_hash"] = canonical_hash(result)
    return result


def project_like(value: Mapping[str, Any], template: Mapping[str, Any]) -> dict[str, Any]:
    result = {}
    for key, expected in template.items():
        actual = value.get(key)
        result[key] = project_like(actual, expected) if isinstance(expected, Mapping) and isinstance(actual, Mapping) else actual
    return result


def rebind_r6(value: Mapping[str, Any], trusted: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(value))
    projected = project_like(result, trusted)
    projected.pop("binding_hash", None)
    result["binding_hash"] = canonical_hash(projected)
    return result


def fixture(subject: Mapping[str, Any]) -> dict[str, Any]:
    ids = sorted(item["ref_id"] for item in subject["decisions"])
    bindings = [
        {"decision_item_id": item["ref_id"], "decision_semantic_hash": item["sha256"]}
        for item in subject["decisions"]
    ]
    projection = {
        "executive_summary": "按申请与评审任务组织产品方向。",
        "sections": [
            {"section_id": "S1_PRODUCT_DIRECTION", "title": "方向", "statements": []},
            {"section_id": "S2_ACCEPTED_BOUNDARIES", "title": "边界", "statements": []},
        ],
    }
    projection["projection_hash"] = canonical_hash(projection)
    r5 = rebind({
        "activation_state": "NOT_ACTIVE",
        "authority_level": "DERIVED_NON_AUTHORITATIVE_HUMAN_PROJECTION",
        "binding_id": "R5-BINDING::TD-INDEPENDENT",
        "candidate_hash": subject["candidate_hash"],
        "candidate_identity": f"{subject['candidate_id']}@1",
        "critic_run_id": "R4-CRITIC::TD-INDEPENDENT",
        "decision_set_hash": canonical_hash(ids),
        "finding_set_hash": "3" * 64,
        "lifecycle": "DRAFT",
        "projection_hash": projection["projection_hash"],
        "projection_run_id": "R5-PROJECTION::TD-INDEPENDENT",
        "r5_tree_hash": "4" * 64,
        "schema_version": "AIPE_M2_R5_HUMAN_REVIEW_PROJECTION_SHADOW_BINDING_V1",
        "support_index_hash": "5" * 64,
    })
    r6 = rebind({
        "accepted_decision_refs": [f"DECISION::{item}" for item in ids],
        "activation": "NOT_ACTIVE",
        "authority": "NON_AUTHORITATIVE_EVIDENCE_BINDING",
        "candidate_ref": {
            "candidate_hash": subject["candidate_hash"],
            "candidate_id": subject["candidate_id"],
            "candidate_identity": f"{subject['candidate_id']}@1",
            "candidate_version": 1,
        },
        "current_runtime_tree": "6" * 64,
        "effects": {"candidate_mutated": False, "decision_created": False, "gate_executed": False},
        "historical_run_classification": "INVALID_DIAGNOSTIC_ONLY",
        "host_evidence": {"external_run_id": "TD-INDEPENDENT"},
        "immutable_artifact": {"file_count": 1, "tree_hash": "7" * 64},
        "runtime_validation": {
            "browser_validation_hash": "8" * 64,
            "manifest_hash": "9" * 64,
            "reconciliation_hash": "a" * 64,
            "trace_hash": "b" * 64,
        },
        "schema_version": "AIPE_M2_R6_EXIT_AUDIT_EVIDENCE_COMPOSITION_V1",
        "state": "AUDIT_DERIVED",
    })
    context = create_trusted_test_gate_evidence_context(
        r5, r6, bindings, test_runtime_id=f"TD-INDEPENDENT::{subject['maturity']}"
    )
    prototype = deepcopy(r6)
    prototype["runtime_validation"].update({"status": "PASS", "surface_total": 2})
    prototype["historical_run"] = {"prototype_run_id": "TD-INDEPENDENT"}
    return {
        "projection": projection,
        "r5": r5,
        "prototype": prototype,
        "context": context,
        "bindings": bindings,
        "reconciliation": {"category_counts": {}, "entries": []},
    }


def q2(subject: Mapping[str, Any], values: Mapping[str, Any], *, mode: str, **overrides: Any) -> dict[str, Any]:
    arguments = {
        "projection": values["projection"],
        "projection_binding": values["r5"],
        "prototype_evidence": values["prototype"],
        "reconciliation": values["reconciliation"],
        "accepted_decisions": values["bindings"],
        "trusted_evidence_context": values["context"],
        "mode": mode,
    }
    arguments.update(overrides)
    return GateReviewConsumer.q2(subject, **arguments)


def record(name: str, expected: str, actual: str, detail: Any = None) -> dict[str, Any]:
    return {"name": name, "expected": expected, "actual": actual, "passed": expected == actual, "detail": detail}


def rejected(name: str, operation: Callable[[], Any], before: Callable[[], Any] | None = None) -> dict[str, Any]:
    state = deepcopy(before()) if before else None
    try:
        detail = operation()
        actual = "ACCEPTED"
    except (TransitionRejected, ValueError, FrozenInstanceError) as exc:
        detail = str(exc)
        actual = "REJECTED"
    unchanged = None if before is None or actual != "REJECTED" else state == before()
    return {**record(name, "REJECTED", actual, detail), "state_unchanged": unchanged}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--aipe-root", type=Path, required=True)
    args = parser.parse_args()
    from tools.m2_shadow.run_r7_relocatable_owner import _bootstrap

    _bootstrap(args.aipe_root, "R7_CORRECTIVE_03_INDEPENDENT_51_CASE_MATRIX")
    cases: list[dict[str, Any]] = []
    forming = candidate("FORMING")
    intent = candidate("INTENT_ACCEPTED")
    forming_fixture = fixture(forming)
    intent_fixture = fixture(intent)
    runtime = initialize_shadow_runtime_gate_evidence_context()

    # 1-6: exact mode × trust-domain matrix.
    matrix = [
        ("SHADOW+SHADOW_RUNTIME", "SHADOW", runtime, "NO_TRUST_ERROR"),
        ("SHADOW+TEST_RUNTIME", "SHADOW", forming_fixture["context"], "TRUST_ERROR"),
        ("SHADOW_REPLAY+SHADOW_RUNTIME", "SHADOW_REPLAY", runtime, "NO_TRUST_ERROR"),
        ("SHADOW_REPLAY+TEST_RUNTIME", "SHADOW_REPLAY", forming_fixture["context"], "TRUST_ERROR"),
        ("SYNTHETIC_SHADOW+TEST_RUNTIME", "SYNTHETIC_SHADOW", forming_fixture["context"], "NO_TRUST_ERROR"),
        ("SYNTHETIC_SHADOW+SHADOW_RUNTIME", "SYNTHETIC_SHADOW", runtime, "TRUST_ERROR"),
    ]
    for name, mode, context, expected in matrix:
        packet = GateReviewConsumer.q1(forming, trusted_evidence_context=context, mode=mode)
        actual = "TRUST_ERROR" if "GATE_RUNTIME_TRUST_DOMAIN_MISMATCH" in packet["blocking_reasons"] else "NO_TRUST_ERROR"
        cases.append(record(name, expected, actual, packet["blocking_reasons"]))

    # 7-9: original caller-selected Decision/R5/R6 bypass and transition authority.
    for mode in ("SHADOW", "SHADOW_REPLAY"):
        packet = q2(intent, intent_fixture, mode=mode)
        cases.append(record(f"exploit-{mode}-readiness", "NOT_READY", packet["readiness"], packet["blocking_reasons"]))
    forged = q2(intent, intent_fixture, mode="SYNTHETIC_SHADOW")
    forged["mode"] = "SHADOW"
    forged["trace_anchors"]["execution_mode"] = "SHADOW"
    forged["readiness"] = "READY_FOR_REVIEW"
    forged["transition_allowed"] = True
    forged["blocking_reasons"] = []
    forged = bind_packet(forged)
    repo = ShadowGateTransitionRepository(intent, trusted_evidence_context=intent_fixture["context"])
    decision = make_shadow_decision(forged, decision_id="TD-BYPASS", outcome="ACCEPT", decided_at=NOW)
    cases.append(rejected("exploit-transition", lambda: repo.apply(forged, decision), lambda: repo.state))

    # 10-14: synthetic positives and supported-API isolation.
    q1_packet = GateReviewConsumer.q1(forming, trusted_evidence_context=forming_fixture["context"], mode="SYNTHETIC_SHADOW")
    q1_repo = ShadowGateTransitionRepository(forming, trusted_evidence_context=forming_fixture["context"])
    q1_result = q1_repo.apply(q1_packet, make_shadow_decision(q1_packet, decision_id="TD-Q1", outcome="ACCEPT", decided_at=NOW))
    cases.append(record("synthetic-Q1-positive", "INTENT_ACCEPTED", q1_result["candidate"]["maturity"]))
    q2_packet = q2(intent, intent_fixture, mode="SYNTHETIC_SHADOW")
    q2_repo = ShadowGateTransitionRepository(intent, trusted_evidence_context=intent_fixture["context"])
    q2_result = q2_repo.apply(q2_packet, make_shadow_decision(q2_packet, decision_id="TD-Q2", outcome="ACCEPT", decided_at=NOW))
    cases.append(record("synthetic-Q2-positive", "DIRECTION_ACCEPTED", q2_result["candidate"]["maturity"]))
    runtime_repo = ShadowGateTransitionRepository(intent)
    cases.append(rejected("synthetic-packet-runtime-replay", lambda: runtime_repo.apply(q2_packet, make_shadow_decision(q2_packet, decision_id="TD-CROSS", outcome="ACCEPT", decided_at=NOW)), lambda: runtime_repo.state))
    cases.append(rejected("trust-marker-mutation", lambda: setattr(intent_fixture["context"], "trust_domain", "SHADOW_RUNTIME")))
    cases.append(rejected("serialized-runtime-context", lambda: validate_trusted_gate_evidence_context({"trust_domain": "SHADOW_RUNTIME"})))

    # 15-20: F1 semantic freshness.
    cases.append(record("F1-positive", "READY_FOR_REVIEW", q1_packet["readiness"]))
    changed = deepcopy(forming)
    changed["decisions"][0]["sha256"] = "f" * 64
    changed_repo = ShadowGateTransitionRepository(changed, trusted_evidence_context=forming_fixture["context"])
    cases.append(rejected("F1-same-id-changed-semantics", lambda: changed_repo.apply(q1_packet, make_shadow_decision(q1_packet, decision_id="TD-F1-CHANGED", outcome="ACCEPT", decided_at=NOW)), lambda: changed_repo.state))
    incomplete = deepcopy(forming)
    incomplete["decisions"][0].pop("sha256")
    incomplete_packet = GateReviewConsumer.q1(incomplete, trusted_evidence_context=forming_fixture["context"], mode="SYNTHETIC_SHADOW")
    cases.append(record("F1-missing-hash", "NOT_READY", incomplete_packet["readiness"], incomplete_packet["blocking_reasons"]))
    for mutation in ("extra", "missing", "substitute"):
        packet = deepcopy(q1_packet)
        bindings = packet["trace_anchors"]["decision_item_bindings"]
        if mutation == "extra": bindings.append({"decision_item_id": "EXTRA", "decision_semantic_hash": "e" * 64})
        elif mutation == "missing": bindings.pop()
        else: bindings[0] = {"decision_item_id": "OTHER", "decision_semantic_hash": "d" * 64}
        packet["trace_anchors"]["decision_content_set_hash"] = canonical_hash(bindings)
        packet = bind_packet(packet)
        target = ShadowGateTransitionRepository(forming, trusted_evidence_context=forming_fixture["context"])
        cases.append(rejected(f"F1-{mutation}-binding", lambda packet=packet, target=target: target.apply(packet, make_shadow_decision(packet, decision_id=f"TD-F1-{mutation}", outcome="ACCEPT", decided_at=NOW)), lambda target=target: target.state))

    # 21-33: F2 exact reviewed artifacts, including REJECT and duplicate tamper.
    for gate, subject, packet, context in (("Q1", forming, q1_packet, forming_fixture["context"]), ("Q2", intent, q2_packet, intent_fixture["context"])):
        refs = list(packet["review_artifact_refs"]) + list(packet["prototype_refs"])
        for outcome in ("ACCEPT", "REJECT"):
            for mutation, altered_refs in (("remove", refs[:-1]), ("replace", refs[:-1] + ["OTHER"]), ("add", refs + ["EXTRA"])):
                altered = make_shadow_decision(packet, decision_id=f"TD-F2-{gate}-{outcome}-{mutation}", outcome=outcome, decided_at=NOW)
                altered["reviewed_artifact_refs"] = altered_refs
                target = ShadowGateTransitionRepository(subject, trusted_evidence_context=context)
                cases.append(rejected(f"F2-{gate}-{outcome}-{mutation}", lambda target=target, altered=altered, packet=packet: target.apply(packet, altered), lambda target=target: target.state))
    duplicate_repo = ShadowGateTransitionRepository(forming, trusted_evidence_context=forming_fixture["context"])
    duplicate = make_shadow_decision(q1_packet, decision_id="TD-F2-DUP", outcome="ACCEPT", decided_at=NOW)
    duplicate_repo.apply(q1_packet, duplicate)
    duplicate["reviewed_artifact_refs"] = ["TAMPERED"]
    cases.append(rejected("F2-tampered-duplicate", lambda: duplicate_repo.apply(q1_packet, duplicate), lambda: duplicate_repo.state))

    # 34-43: R5 exact binding remains mandatory in the valid synthetic trust domain.
    r5_mutations = {
        "candidate": ("candidate_hash", "0" * 64), "decisions": ("decision_set_hash", "1" * 64),
        "finding": ("finding_set_hash", "2" * 64), "support": ("support_index_hash", "3" * 64),
        "projection-id": ("projection_run_id", "OTHER"), "projection-hash": ("projection_hash", "4" * 64),
        "tree": ("r5_tree_hash", "5" * 64), "binding-id": ("binding_id", "OTHER"),
        "lifecycle": ("lifecycle", "ACTIVE"), "authority": ("authority_level", "PRODUCT_AUTHORITY"),
    }
    for name, (field, value) in r5_mutations.items():
        altered = deepcopy(intent_fixture["r5"]); altered[field] = value; altered = rebind(altered)
        packet = q2(intent, intent_fixture, mode="SYNTHETIC_SHADOW", projection_binding=altered)
        cases.append(record(f"R5-{name}", "NOT_READY", packet["readiness"], packet["blocking_reasons"]))

    # 44-51: R6 exact binding remains mandatory in the valid synthetic trust domain.
    r6_mutations = {
        "runtime": lambda value: value.__setitem__("current_runtime_tree", "0" * 64),
        "artifact": lambda value: value["immutable_artifact"].__setitem__("tree_hash", "1" * 64),
        "manifest": lambda value: value["runtime_validation"].__setitem__("manifest_hash", "2" * 64),
        "trace": lambda value: value["runtime_validation"].__setitem__("trace_hash", "3" * 64),
        "reconciliation": lambda value: value["runtime_validation"].__setitem__("reconciliation_hash", "4" * 64),
        "browser": lambda value: value["runtime_validation"].__setitem__("browser_validation_hash", "5" * 64),
        "authority": lambda value: value.__setitem__("authority", "PRODUCT_AUTHORITY"),
        "activation": lambda value: value.__setitem__("activation", "ACTIVE"),
    }
    for name, mutate in r6_mutations.items():
        altered = deepcopy(intent_fixture["prototype"]); mutate(altered)
        altered = rebind_r6(altered, intent_fixture["context"].r6_composition)
        packet = q2(intent, intent_fixture, mode="SYNTHETIC_SHADOW", prototype_evidence=altered)
        cases.append(record(f"R6-{name}", "NOT_READY", packet["readiness"], packet["blocking_reasons"]))

    failed = [item["name"] for item in cases if not item["passed"]]
    payload = {
        "schema_version": "AIPE_M2_R7_TRUST_DOMAIN_INDEPENDENT_51_CASE_RESULT_V1",
        "status": "PASS" if len(cases) == 51 and not failed else "FAIL",
        "case_count": len(cases),
        "failed_cases": failed,
        "producer_test_modules_imported": False,
        "external_host_calls": 0,
        "cases": cases,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "case_count": len(cases), "failed_cases": failed}))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
