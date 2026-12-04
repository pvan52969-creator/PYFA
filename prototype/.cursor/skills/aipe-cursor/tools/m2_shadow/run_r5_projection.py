#!/usr/bin/env python3
"""Run exactly one authorized R5 projection against immutable Accepted R3/R4 inputs."""

from __future__ import annotations

import argparse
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

from aipe_vnext_m2.packaging.identity import executable_tree_identity, file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.projection import ExecutingHumanReviewProjectionHost, HumanReviewProjectionRunner, canonical_hash  # noqa: E402


R3_RUN = "SHADOW-R3-20260829T012500Z"
R3_CANDIDATE = "R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z"
R4_RUN = "CRITIC-R4-20260829T123648Z"
AUTHORIZATION_SCOPE = "AIPE_VNEXT_M2_R5_HUMAN_REVIEW_PROJECTION_FOCUSED_CORRECTIVE_01_ONLY"


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def global_value(package: Mapping[str, Any], item_id: str) -> Any:
    for item in package.get("global", []):
        if item.get("item_id") == item_id:
            return item.get("value")
    raise ValueError(f"R3 context item missing: {item_id}")


def write_json(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--accepted-r3-workspace", type=Path, required=True)
    parser.add_argument("--accepted-r4-workspace", type=Path, required=True)
    parser.add_argument("--live-host-adapter", required=True)
    parser.add_argument("--provider-identity", required=True); parser.add_argument("--model-identity", required=True)
    parser.add_argument("--host-adapter-identity", required=True); parser.add_argument("--host-adapter-version", required=True)
    parser.add_argument("--projection-run-id"); parser.add_argument("--frozen-executable-tree-hash", required=True)
    parser.add_argument("--authorization-scope", required=True); parser.add_argument("--authorized-call-count", type=int, required=True)
    parser.add_argument("--host-data-send-authorized", required=True)
    parser.add_argument("--codex-local-state-access-authorized", required=True)
    parser.add_argument("--codex-local-state-write-authorized", required=True)
    args = parser.parse_args()
    if args.authorization_scope != AUTHORIZATION_SCOPE:
        raise ValueError("R5_AUTHORIZATION_SCOPE_MISMATCH")
    if args.authorized_call_count != 1:
        raise ValueError("R5_AUTHORIZED_CALL_COUNT_MISMATCH")
    if args.host_data_send_authorized != "YES" or args.codex_local_state_access_authorized != "YES" or args.codex_local_state_write_authorized != "YES_FOR_CODEX_OWN_RUNTIME_STATE_ONLY":
        raise ValueError("R5_EXACT_AUTHORIZATION_FIELDS_MISSING")
    tree = executable_tree_identity(SKILL_ROOT)
    if args.frozen_executable_tree_hash != tree.tree_hash:
        raise ValueError("FROZEN_EXECUTABLE_TREE_HASH_MISMATCH")
    r3 = args.accepted_r3_workspace.resolve(strict=True); r4 = args.accepted_r4_workspace.resolve(strict=True)
    protected = [r3, r4, WORKSPACE.parent / "M2-R4.1-CRITIC-GUIDED-REVISION-v0.1", WORKSPACE.parent / "M2-R2-AUTHORITY-VIEW-EXT-v0.1", WORKSPACE.parent / "M2-R2-GUARDRAIL-v0.1", WORKSPACE.parent / "M2-R1-CANDIDATE-v0.1", WORKSPACE.parent / "M2-R0-FOUNDATION-v0.1", Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"), Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试")]
    policy = PathWritePolicy.create([WORKSPACE], protected); writer = ShadowWriter(WORKSPACE, policy)
    run_id = args.projection_run_id or f"PROJECTION::R5::{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_dir = run_id.replace("::", "-")
    if (WORKSPACE / "shadow/projection-runs" / run_dir).exists():
        raise ValueError("R5_PROJECTION_RUN_ALREADY_EXISTS")
    r3_version = r3 / "shadow/candidates" / R3_CANDIDATE / "versions/00000004"
    candidate_path = r3_version / "candidate.json"
    finding_path = r4 / "shadow/critic-runs" / R4_RUN / "findings/finding-set.json"
    candidate = read(candidate_path); finding_set = read(finding_path)
    candidate_pre = file_sha256(candidate_path); finding_pre = file_sha256(finding_path)
    r3_tree_pre = tree_identity(r3); r4_tree_pre = tree_identity(r4)
    global_context = read(r3 / "shadow/runs" / R3_RUN / "context/global-context.json")
    freeze = read(r3 / "shadow/runs" / R3_RUN / "authority/run-authority-freeze.json")
    goal = global_value(global_context, "GLOBAL::GOAL"); intent = global_value(global_context, "GLOBAL::INTENT")
    decisions = global_value(global_context, "GLOBAL::DECISIONS"); capability = global_value(global_context, "GLOBAL::PRODUCT_CAP")
    module_name, function_name = args.live_host_adapter.split(":", 1)
    host = ExecutingHumanReviewProjectionHost(getattr(importlib.import_module(module_name), function_name), provider_identity=args.provider_identity, model_identity=args.model_identity, adapter_identity=args.host_adapter_identity, adapter_version=args.host_adapter_version)
    contract_hash = canonical_hash({"policy": file_sha256(SKILL_ROOT / "policies/m2/r5-human-review-projection-policy-v1.yaml"), "projection_contract": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/projection/contracts.py"), "support_contract": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/projection/support.py"), "attention_schema": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_HUMAN_ATTENTION_ITEM_V1.yaml"), "projection_schema": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_HUMAN_REVIEW_PROJECTION_V1.yaml"), "support_index_schema": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROJECTION_SUPPORT_INDEX_V1.yaml")})
    result = HumanReviewProjectionRunner(host, projection_contract_hash=contract_hash).run(
        projection_run_id=run_id, projection_id=f"R5_HUMAN_REVIEW::{run_id}", candidate_value=candidate,
        goal=goal, scope=intent.get("scope_names", []), accepted_decisions=decisions, finding_set=finding_set,
        authority_snapshot_ref={"snapshot_id": freeze["authority_snapshot_id"], "snapshot_hash": freeze["authority_snapshot_hash"], "freeze_id": freeze["run_authority_freeze_id"], "freeze_hash": freeze["freeze_hash"]},
        capability_context=capability, source_paths=[str(candidate_path), str(finding_path), str(r3 / "shadow/runs" / R3_RUN / "context/global-context.json")],
    )
    if file_sha256(candidate_path) != candidate_pre or file_sha256(finding_path) != finding_pre or tree_identity(r3) != r3_tree_pre or tree_identity(r4) != r4_tree_pre:
        raise RuntimeError("R5_PROTECTED_ACCEPTED_INPUT_MUTATED")
    prefix = f"shadow/projection-runs/{run_dir}"
    writer.write_text(Path(f"{prefix}/PROPOSED-HUMAN-REVIEW.md"), result["human_review_markdown"])
    writer.write_text(Path(f"{prefix}/human-review-projection.yaml"), yaml.safe_dump(result["projection"], allow_unicode=True, sort_keys=False))
    writer.write_text(Path(f"{prefix}/human-attention-items.yaml"), yaml.safe_dump({"schema_version": "AIPE_M2_HUMAN_ATTENTION_ITEM_SET_V1", "items": result["attention_items"]}, allow_unicode=True, sort_keys=False))
    writer.write_text(Path(f"{prefix}/projection-support-index.yaml"), yaml.safe_dump(result["request"]["context"]["projection_support_index"], allow_unicode=True, sort_keys=False))
    write_json(writer, f"{prefix}/projection-run.json", {"status": "PASS", "projection_run_id": run_id, "projection_hash": result["projection"]["projection_hash"], "support_index_hash": result["request"]["context"]["projection_support_index"]["support_index_hash"], "input_package_hash": result["request"]["context"]["input_package_hash"], "host_schema_hash": result["schema_preflight"]["schema_hash"], "projection_contract_hash": contract_hash, "unsupported_product_claim_count": result["claim_support_validation"]["unsupported_product_claim_count"], "critical_human_review_omission_count": 0, "r5_tree_hash": tree.tree_hash, "accepted_inputs_unchanged": True, "real_host": True})
    if not host.last_evidence:
        raise RuntimeError("REAL_R5_HOST_EVIDENCE_MISSING")
    write_json(writer, f"{prefix}/host/request.json", host.last_evidence["request"]); write_json(writer, f"{prefix}/host/response.json", host.last_evidence["response"]); write_json(writer, f"{prefix}/host/receipt.json", host.last_evidence["receipt"])
    binding = {"schema_version": "AIPE_M2_R5_HUMAN_REVIEW_PROJECTION_SHADOW_BINDING_V1", "binding_id": f"M2_R5_HUMAN_REVIEW_PROJECTION_SHADOW_BINDING::{run_id}", "mode": "SHADOW", "lifecycle": "DRAFT", "activation_state": "NOT_ACTIVE", "authority_level": "DERIVED_NON_AUTHORITATIVE_HUMAN_PROJECTION", "candidate_identity": result["projection"]["candidate_ref"]["candidate_identity"], "candidate_hash": candidate["candidate_hash"], "critic_run_id": finding_set["critic_run_id"], "finding_set_hash": finding_set["finding_set_hash"], "decision_set_hash": canonical_hash(decisions), "projection_run_id": run_id, "projection_hash": result["projection"]["projection_hash"], "support_index_hash": result["request"]["context"]["projection_support_index"]["support_index_hash"], "r5_tree_hash": tree.tree_hash}
    binding["binding_hash"] = canonical_hash(binding); write_json(writer, f"shadow/bindings/{run_dir}/r5-shadow-binding.json", binding)
    print(json.dumps({"status": "PASS", "projection_run_id": run_id, "projection_hash": result["projection"]["projection_hash"], "attention_item_count": len(result["attention_items"]), "r5_tree_hash": tree.tree_hash}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
