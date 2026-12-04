#!/usr/bin/env python3
"""Run one isolated R3 synthesis from read-only Real Canary accepted inputs."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.governance import (
    bind_shadow_runtime_repository,
    create_authority_snapshot,
    initialize_shadow_runtime_repository_bootstrap,
)
from aipe_vnext_m2.governance.policy import resolve_guardrail_policy
from aipe_vnext_m2.kernel.binding import BindingValue, ShadowExecutionBinding, ValueState
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter
from aipe_vnext_m2.packaging.identity import executable_tree_identity, tree_identity
from aipe_vnext_m2.product.store import CandidateRepository
from aipe_vnext_m2.synthesis import (
    ContextAssembler,
    ContextItem,
    ExecutingStructuredHost,
    QuickShadowSynthesisRunner,
    RecordedStructuredHost,
)
from verify_host_execution import verify_run


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_yaml(path: Path) -> Mapping[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, Mapping):
        raise ValueError(f"expected mapping: {path}")
    return value


def write_json(writer: ShadowWriter, path: str, value: Any) -> None:
    writer.write_text(Path(path), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def write_host_call_artifacts(writer: ShadowWriter, run_dir_name: str, executions) -> None:
    for sequence, execution in enumerate(executions, 1):
        prefix = f"shadow/runs/{run_dir_name}/host/calls/{sequence:04d}"
        write_json(writer, f"{prefix}/request.json", execution["request"])
        write_json(writer, f"{prefix}/raw-response.json", execution["response"])
        write_json(writer, f"{prefix}/receipt.json", execution["receipt"])


def item(item_id, source_type, source_ref, authority_class, why, value):
    return ContextItem(item_id, source_type, source_ref, authority_class, why, value)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--canary-root", type=Path, required=True)
    host_group = parser.add_mutually_exclusive_group(required=True)
    host_group.add_argument("--host-result", type=Path, help="static regression recording; never real Host evidence")
    host_group.add_argument("--live-host-adapter", help="import path module:function for an actual Host executor")
    parser.add_argument("--provider-identity")
    parser.add_argument("--model-identity")
    parser.add_argument("--host-adapter-identity")
    parser.add_argument("--host-adapter-version")
    parser.add_argument("--execution-id")
    args = parser.parse_args()
    canary = args.canary_root.resolve()
    execution_id = args.execution_id or f"SHADOW::R3::{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_dir_name = execution_id.replace("::", "-")
    run_root = WORKSPACE / "shadow/runs" / run_dir_name
    protected = [
        Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"), canary,
        WORKSPACE.parent / "M2-R0-FOUNDATION-v0.1", WORKSPACE.parent / "M2-R1-CANDIDATE-v0.1",
        WORKSPACE.parent / "M2-R2-GUARDRAIL-v0.1",
        WORKSPACE.parent / "M2-R2-AUTHORITY-VIEW-EXT-v0.1",
        WORKSPACE.parent / "M2-R3-QUICK-SHADOW-v0.1",
    ]
    policy = PathWritePolicy.create([WORKSPACE], protected)
    writer = ShadowWriter(WORKSPACE, policy)

    selected = {
        "accepted_intent": canary / "aipe-quick/current/q1-human-decision-authority.yaml",
        "intent_handoff": canary / "aipe-quick/product/product-functional-model-intent-handoff.yaml",
        "accepted_decisions": canary / "aipe-quick/product/human-decision-items.yaml",
        "application_topology": canary / "aipe-quick/design/application-topology.yaml",
        "design_system": canary / "aipe-quick/design/canonical-design-baseline.yaml",
    }
    for path in selected.values():
        if not path.is_file():
            raise FileNotFoundError(path)
    accepted = read_yaml(selected["accepted_intent"])
    handoff = read_yaml(selected["intent_handoff"])
    decisions_doc = read_yaml(selected["accepted_decisions"])
    topology = read_yaml(selected["application_topology"])
    design = read_yaml(selected["design_system"])
    if args.host_result:
        host_doc = json.loads(args.host_result.read_text(encoding="utf-8"))
        host = RecordedStructuredHost(
            host_doc["responses"], model_identity=host_doc["model_identity"],
            evidence_ref=host_doc["host_evidence_ref"], tool_context=host_doc.get("tool_context", {}),
        )
    else:
        identities = (args.provider_identity, args.model_identity, args.host_adapter_identity, args.host_adapter_version)
        if not all(identities):
            raise ValueError("live Host requires provider/model/adapter identity and adapter version")
        if ":" not in args.live_host_adapter:
            raise ValueError("--live-host-adapter must be module:function")
        module_name, function_name = args.live_host_adapter.split(":", 1)
        executor = getattr(importlib.import_module(module_name), function_name)
        if not callable(executor):
            raise TypeError("live Host adapter target must be callable")
        host = ExecutingStructuredHost(
            executor, provider_identity=args.provider_identity, model_identity=args.model_identity,
            adapter_identity=args.host_adapter_identity, adapter_version=args.host_adapter_version,
        )
        host_doc = {"model_identity": args.model_identity, "tool_context": host.tool_context}
    decisions = [entry for entry in decisions_doc.get("items", []) if entry.get("status") == "HUMAN_CONFIRMED"]
    goal = str(accepted.get("details", {}).get("positioning", {}).get("statement", ""))
    if not goal or not decisions:
        raise ValueError("BLOCKED_BY_INPUT_AUTHORITY_GAP")

    tree = executable_tree_identity(SKILL_ROOT)
    r2_policy = resolve_guardrail_policy()
    manifest = {
        "schema_version": "AIPE_M2_R3_SHADOW_INPUT_MANIFEST_V1",
        "shadow_execution_id": execution_id, "routing": "NON_ROUTING",
        "authority_level": "NON_AUTHORITATIVE", "activation_state": "NOT_ACTIVE",
        "goal_hash": hashlib.sha256(goal.encode("utf-8")).hexdigest(),
        "sources": {name: {"path": str(path), "sha256": sha256_file(path)} for name, path in selected.items()},
        "accepted_intent": {"ref": handoff.get("accepted_product_candidate_ref"), "sha256": sha256_file(selected["intent_handoff"])},
        "accepted_decisions": [{"decision_item_id": value["decision_item_id"],
                                "sha256": hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}
                               for value in decisions],
        "authority_source": {"ref": str(selected["accepted_intent"]), "sha256": sha256_file(selected["accepted_intent"])},
        "product_capability_envelope": {"ref": "HG-Q1 accepted scope", "sha256": sha256_file(selected["accepted_intent"])},
        "design_system": {"ref": str(selected["design_system"]), "sha256": sha256_file(selected["design_system"])},
        "model_identity": host.model_identity, "tool_context": host.tool_context,
        "r2_policy": r2_policy.to_dict(), "r3_skill_tree_hash": tree.tree_hash,
        "m1_composed_output_used_as_target": False,
    }

    global_items = (
        item("GLOBAL::GOAL", "GOAL", "GOAL::REAL_CANARY_HG_Q1", "PRODUCT_GOAL_INTENT", "anchor synthesis", {"statement": goal}),
        item("GLOBAL::INTENT", "ACCEPTED_INTENT", str(handoff.get("accepted_product_candidate_ref")), "PRODUCT_GOAL_INTENT", "consume accepted product intent", {"scope_names": [value.get("name") for value in accepted.get("details", {}).get("scope", [])]}),
        item("GLOBAL::DECISIONS", "ACCEPTED_DECISIONS", str(selected["accepted_decisions"]), "ACCEPTED_DECISION", "preserve accepted decisions", [{"id": value["decision_item_id"], "statement": value["statement"]} for value in decisions]),
        item("GLOBAL::CANDIDATE", "CANDIDATE_SUMMARY", "SHADOW_CANDIDATE::BASE", "PRODUCT_CONTEXT", "bind current shadow base", {"maturity": "INTENT_ACCEPTED", "one_product_candidate": True}),
        item("GLOBAL::PRODUCT_CAP", "PRODUCT_CAPABILITY_ENVELOPE", "CAP::CANARY_PRODUCT", "CAPABILITY", "allow established Product capability independent of implementation", {"status": "ESTABLISHED", "implementation_evidence": "NOT_IMPLEMENTATION_EVIDENCE"}),
        item("GLOBAL::HARD", "HARD_CONSTRAINT_SUMMARY", str(selected["accepted_intent"]), "HARD_AUTHORITY", "constrain permission, scope, lifecycle and source", {"decision_count": len(decisions), "missing_permission": "FAIL_CLOSED"}),
        item("GLOBAL::APPS", "APPLICATION_ROLE_SUMMARY", str(selected["application_topology"]), "PRODUCT_CONTEXT", "orient whole-product topology", {"schema_version": topology.get("schema_version"), "source_hash": sha256_file(selected["application_topology"])}),
        item("GLOBAL::DESIGN", "DESIGN_SYSTEM_REF", str(selected["design_system"]), "DESIGN_GUIDANCE", "guide ordinary solution choices without becoming Product authority", {"schema_version": design.get("schema_version"), "source_hash": sha256_file(selected["design_system"])}),
    )
    assembler = ContextAssembler(global_items)
    jit = {
        "WHOLE_PRODUCT_SKELETON": (
            item("JIT::SCOPE", "DOMAIN_SCOPE", str(selected["accepted_intent"]), "PRODUCT_CONTEXT", "current whole-product scope", {"capability_domains": [value.get("name") for value in accepted.get("details", {}).get("scope", [])]}),
            item("JIT::DECISION", "RELEVANT_DECISIONS", str(selected["accepted_decisions"]), "ACCEPTED_DECISION", "application, role and scope constraints", [{"id": value["decision_item_id"], "statement": value["statement"]} for value in decisions]),
        ),
        "DIRECTION_SLICE_ELABORATION": (
            item("JIT::JOURNEY", "RELEVANT_JOURNEY", "JOURNEY::CURRENT", "PRODUCT_CONTEXT", "elaborate representative direction slices", {"focus": ["申请", "评审", "认定", "就业"]}),
            item("JIT::GUIDANCE", "RELEVANT_DESIGN_GUIDANCE", str(selected["design_system"]), "DESIGN_GUIDANCE", "ordinary UX composition", {"solution_freedom": ["modal_or_drawer", "field_order", "action_grouping"]}),
        ),
    }
    content = {
        "intent": {"summary": goal, "accepted_intent_ref": handoff.get("accepted_product_candidate_ref")},
        "scope": {"included": [value.get("name") for value in accepted.get("details", {}).get("scope", [])], "shadow_only": True},
        **{name: [] for name in ("roles", "business_objects", "capabilities", "journeys", "workflows", "lifecycles", "permissions", "data_scopes", "applications", "navigation", "pages", "page_responsibilities", "actions", "fields", "exceptions", "solution_choices")},
        "decisions": [{"ref_id": value["decision_item_id"], "ref_type": "ACCEPTED_DECISION"} for value in decisions],
        "assumptions": [], "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": "SOURCE::REAL_CANARY_ACCEPTED_INPUT", "ref_type": "SOURCE"}],
        "product_capability_refs": [{"ref_id": "CAP::CANARY_PRODUCT", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "execution_capability_refs": [],
    }
    def snapshot_factory(base, info):
        snapshot_id = f"R3_RUN_AUTHORITY_SNAPSHOT::{execution_id}"
        facts = [
            {"fact_id": "FACT::SOURCE", "responsibility": "SOURCE", "subject_ref": "SOURCE::REAL_CANARY_ACCEPTED_INPUT", "authority_ref": str(selected["accepted_intent"]), "status": "ACTIVE", "effect": "ALLOW", "entity_type": "SOURCE"},
            {"fact_id": "FACT::PRODUCT_CAP", "responsibility": "CAPABILITY", "subject_ref": "CAP::CANARY_PRODUCT", "authority_ref": str(selected["accepted_intent"]), "status": "ACTIVE", "effect": "ALLOW", "capability_status": "ESTABLISHED"},
        ]
        facts.extend({"fact_id": f"FACT::{value['decision_item_id']}", "responsibility": "DECISION", "subject_ref": value["decision_item_id"], "authority_ref": str(selected["accepted_decisions"]), "status": "ACTIVE", "effect": "ALLOW", "decision_status": "ACCEPTED"} for value in decisions)
        delta_ids = tuple(info.get("delta_ids", ())) or ((info["delta_id"],) if info.get("delta_id") else ())
        for index, delta_id in enumerate(delta_ids, 1):
            target = "INTENT_ACCEPTED" if delta_id == "R3::ACCEPTED_INPUT_BINDING" else "DIRECTION_ACCEPTED"
            facts.append({"fact_id": f"FACT::MATURITY::{base['candidate_version']}::{index}", "responsibility": "CANDIDATE_STATE", "subject_ref": delta_id, "authority_ref": "R1::SHADOW_TEST_TRANSITION", "status": "ACTIVE", "effect": "ALLOW", "allowed_maturities": [target]})
        run_execution_id = info.get("shadow_execution_id")
        if run_execution_id:
            facts.extend((
                {"fact_id": "FACT::RUN::EXECUTION", "responsibility": "SOURCE", "subject_ref": str(run_execution_id), "authority_ref": "R3::RUN_INITIALIZATION", "status": "ACTIVE", "effect": "ALLOW", "entity_type": "SHADOW_EXECUTION"},
                {"fact_id": "FACT::RUN::FREEZE", "responsibility": "SOURCE", "subject_ref": f"RUN_AUTHORITY_FREEZE::{run_execution_id}", "authority_ref": "R3::RUN_INITIALIZATION", "status": "ACTIVE", "effect": "ALLOW", "entity_type": "RUN_AUTHORITY_FREEZE"},
                {"fact_id": "FACT::RUN::SNAPSHOT", "responsibility": "SOURCE", "subject_ref": snapshot_id, "authority_ref": "R3::RUN_INITIALIZATION", "status": "ACTIVE", "effect": "ALLOW", "entity_type": "AUTHORITY_SNAPSHOT"},
                {"fact_id": "FACT::RUN::POLICY", "responsibility": "SOURCE", "subject_ref": "AIPE_M2_R2_MACHINE_GUARDRAIL", "authority_ref": "R3::RUN_INITIALIZATION", "status": "ACTIVE", "effect": "ALLOW", "entity_type": "GUARDRAIL_POLICY"},
            ))
        return create_authority_snapshot({
            "snapshot_id": snapshot_id,
            "snapshot_version": "1",
            "candidate_id": base["candidate_id"],
            "candidate_version": base["candidate_version"],
            "shadow_execution_id": execution_id,
            "facts": facts,
        })

    repository = CandidateRepository(WORKSPACE / "shadow/candidates", policy)
    bootstrap_context = initialize_shadow_runtime_repository_bootstrap()
    repository_binding = bind_shadow_runtime_repository(bootstrap_context, repository)
    runner = QuickShadowSynthesisRunner(repository_binding=repository_binding, context_assembler=assembler, host=host,
                                        snapshot_factory=snapshot_factory, max_guardrail_repair_rounds=2)
    input_manifest_hash = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    manifest["invocation_manifest_hash"] = input_manifest_hash
    candidate_id = f"R3_AUTHORITY_VIEW_INTEGRATION_{execution_id.replace('::', '_')}"
    manifest["trusted_repository_binding"] = {
        **repository_binding.provenance(),
        "repository_identity": repository_binding.repository_identity,
        "repository_root_identity": repository_binding.repository_root_identity,
        "runtime_context_id": repository_binding.runtime_context_id,
        "trust_domain": repository_binding.trust_domain,
        "trust_source": repository_binding.trust_source,
    }
    result = runner.run(shadow_execution_id=execution_id, candidate_id=candidate_id,
                        metadata={"created_by": "R3_QUICK_SYNTHESIS", "authority": "NON_AUTHORITATIVE", "activation": "NOT_ACTIVE"},
                        accepted_input_content=content, jit_by_task=jit,
                        input_manifest_hash=input_manifest_hash)
    write_json(writer, f"shadow/runs/{run_dir_name}/host/host-execution-evidence.json", list(result.host_execution_evidence))
    write_host_call_artifacts(writer, run_dir_name, result.host_execution_evidence)
    host_mode = host.tool_context["execution_mode"]
    verification = verify_run(
        run_root, require_real=host_mode == "REAL_HOST", require_success=result.status == "PASS",
    )
    write_json(writer, f"shadow/runs/{run_dir_name}/host/host-execution-verification.json", verification)
    if result.status != "PASS" or not result.candidate_identity:
        write_json(writer, f"shadow/runs/{run_dir_name}/evidence/shadow-run-result.json", result.to_dict())
        write_json(writer, f"shadow/runs/{run_dir_name}/authority/run-authority-freezes.json", list(result.authority_freezes))
        print(json.dumps({"status": result.status, "run_root": str(run_root)}))
        return 2
    final_candidate = repository.read(candidate_id)
    if len(result.authority_freezes) != 1:
        raise RuntimeError("RUN_AUTHORITY_FREEZE_COUNT_INVALID")
    run_freeze = result.authority_freezes[0]
    manifest["run_authority_freeze"] = {
        "run_authority_freeze_id": run_freeze["run_authority_freeze_id"],
        "run_authority_freeze_hash": run_freeze["freeze_hash"],
    }
    manifest["authority_snapshots"] = [{
        "snapshot_id": run_freeze["authority_snapshot_id"],
        "snapshot_version": run_freeze["authority_snapshot_version"],
        "snapshot_hash": run_freeze["authority_snapshot_hash"],
        "candidate_id": final_candidate["candidate_id"],
        "candidate_version": result.evaluation_bindings[0]["base_candidate_version"],
    }]
    manifest["authority_views"] = list(result.authority_views)
    manifest["evaluation_bindings"] = list(result.evaluation_bindings)
    binding = ShadowExecutionBinding(
        binding_id="M2_R3_AUTHORITY_VIEW_INTEGRATION_BINDING",
        skill_package_identity=BindingValue(ValueState.BOUND, "AIPE_VNEXT_M2_R3_AUTHORITY_VIEW_INTEGRATION"),
        skill_tree_hash=BindingValue(ValueState.BOUND, tree.tree_hash),
        graph_identity=BindingValue(ValueState.BOUND, "AIPE_M2_CONVERGENCE_GRAPH_V1@v1-r3-authority-view-integration"),
        policy_identity=BindingValue(ValueState.BOUND, "AIPE_M2_R3_QUICK_SHADOW_SYNTHESIS@1.0.0"),
        runtime_execution_identity=BindingValue(ValueState.BOUND, execution_id), product_candidate_identity=BindingValue(ValueState.BOUND, result.candidate_identity),
        gate_candidate_ref=BindingValue(ValueState.UNBOUND), shadow_root=str(WORKSPACE / "shadow"),
        current_observation_digest=tree_identity(Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")).tree_hash,
        assurance_profile="R3_QUICK_SHADOW", lifecycle="DRAFT",
    )
    binding.validate(policy, current_skill_tree_hash=tree.tree_hash, candidate_resolver=repository.read)
    result_dict = result.to_dict()
    write_json(writer, f"shadow/runs/{run_dir_name}/input/shadow-input-manifest.json", manifest)
    write_json(writer, f"shadow/runs/{run_dir_name}/context/global-context.json", result.contexts[0])
    write_json(writer, f"shadow/runs/{run_dir_name}/context/jit-context.json", result.contexts[1])
    write_json(writer, f"shadow/runs/{run_dir_name}/synthesis/synthesis-tasks.json", list(result.tasks))
    write_json(writer, f"shadow/runs/{run_dir_name}/synthesis/whole-product-skeleton.json", result.skeleton)
    last_response = result.host_execution_evidence[-1]["response"] if result.host_execution_evidence else {}
    write_json(writer, f"shadow/runs/{run_dir_name}/synthesis/synthesis-summary.json", {"model_identity": host.model_identity, "host_calls": list(result.host_calls), "summary": last_response.get("synthesis_summary", "")})
    write_json(writer, f"shadow/runs/{run_dir_name}/authority/run-authority-freezes.json", list(result.authority_freezes))
    write_json(writer, f"shadow/runs/{run_dir_name}/authority/run-authority-freeze.json", run_freeze)
    write_json(writer, f"shadow/runs/{run_dir_name}/authority/authority-views.json", list(result.authority_views))
    write_json(writer, f"shadow/runs/{run_dir_name}/authority/evaluation-bindings.json", list(result.evaluation_bindings))
    write_json(writer, f"shadow/runs/{run_dir_name}/authority/trusted-repository-binding.json", manifest["trusted_repository_binding"])
    write_json(writer, f"shadow/runs/{run_dir_name}/authority/proposed-capability-needs.json", list(result.proposed_capability_needs))
    write_json(writer, f"shadow/runs/{run_dir_name}/deltas/proposed-deltas.json", list(result.deltas))
    write_json(writer, f"shadow/runs/{run_dir_name}/guardrail/r2-verdicts.json", list(result.verdicts))
    write_json(writer, f"shadow/runs/{run_dir_name}/candidate/commit-receipts.json", list(result.receipts))
    write_json(writer, f"shadow/runs/{run_dir_name}/candidate/final-shadow-candidate.json", final_candidate)
    write_json(writer, f"shadow/runs/{run_dir_name}/evidence/coverage-evidence.json", [{"delta_id": value["delta_id"], "coverage_status": value["coverage_status"], "coverage_evidence_hash": value["coverage_evidence_hash"]} for value in result.verdicts])
    write_json(writer, f"shadow/runs/{run_dir_name}/evidence/semantic-stability.json", {"trial_count": 1, "status": "RECORDED_NOT_THRESHOLD_GATED", "stable_core": ["roles", "core_tasks", "journeys", "workflow_semantics", "major_product_direction"], "solution_variation_allowed": ["page_grouping", "action_grouping", "placement"]})
    write_json(writer, f"shadow/runs/{run_dir_name}/evidence/shadow-run-result.json", result_dict)
    write_json(writer, f"shadow/runs/{run_dir_name}/evidence/run-receipt.json", {"schema_version": "AIPE_M2_R3_SHADOW_RUN_RECEIPT_V1", "shadow_execution_id": execution_id, "run_authority_freeze_id": run_freeze["run_authority_freeze_id"], "run_authority_freeze_hash": run_freeze["freeze_hash"], "status": "PASS", "candidate_identity": result.candidate_identity, "authority": "NON_AUTHORITATIVE", "activation": "NOT_ACTIVE", "routing": "NON_ROUTING", "formal_gate_effect": "NONE", "host_execution_mode": host_mode, "real_host_synthesis_verified": host_mode == "REAL_HOST"})
    write_json(writer, "shadow/binding/shadow-binding.json", binding.to_dict())
    print(json.dumps({"status": "PASS", "shadow_execution_id": execution_id, "candidate_identity": result.candidate_identity, "run_root": str(run_root), "skill_tree_hash": tree.tree_hash}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
