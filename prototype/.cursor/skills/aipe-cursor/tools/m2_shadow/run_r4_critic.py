#!/usr/bin/env python3
"""Run one R4 holistic Critic against an immutable Accepted R3 Candidate."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.critic import ExecutingCriticHost, FindingStore, HolisticProductCriticRunner, RecordedCriticHost, canonical_hash  # noqa: E402
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import executable_tree_identity, file_sha256, tree_identity  # noqa: E402


R3_EXECUTION_DIR = "SHADOW-R3-20260829T012500Z"
R3_CANDIDATE_ID = "R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z"


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def global_value(package: Mapping[str, Any], item_id: str) -> Any:
    for item in package.get("global", []):
        if item.get("item_id") == item_id:
            return item.get("value")
    raise ValueError(f"R3 context item missing: {item_id}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--accepted-r3-workspace", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--live-host-adapter")
    group.add_argument("--recorded-host-result", type=Path)
    parser.add_argument("--provider-identity")
    parser.add_argument("--model-identity")
    parser.add_argument("--host-adapter-identity")
    parser.add_argument("--host-adapter-version")
    parser.add_argument("--critic-run-id")
    parser.add_argument("--frozen-executable-tree-hash")
    parser.add_argument("--authorization-scope")
    parser.add_argument("--authorized-call-count", type=int)
    args = parser.parse_args()

    r3 = args.accepted_r3_workspace.resolve(strict=True)
    run_id = args.critic_run_id or f"CRITIC::R4::{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_dir = run_id.replace("::", "-")
    protected = [
        r3,
        WORKSPACE.parent / "M2-R2-AUTHORITY-VIEW-EXT-v0.1",
        WORKSPACE.parent / "M2-R2-GUARDRAIL-v0.1",
        WORKSPACE.parent / "M2-R1-CANDIDATE-v0.1",
        WORKSPACE.parent / "M2-R0-FOUNDATION-v0.1",
        WORKSPACE.parent / "M2-R3-QUICK-SHADOW-v0.1",
        Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
        Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
    ]
    policy = PathWritePolicy.create([WORKSPACE], protected)
    writer = ShadowWriter(WORKSPACE, policy)
    r3_run = r3 / "shadow/runs" / R3_EXECUTION_DIR
    candidate_path = r3_run / "candidate/final-shadow-candidate.json"
    candidate = read(candidate_path)
    candidate_tree = r3 / "shadow/candidates" / R3_CANDIDATE_ID
    candidate_tree_before = tree_identity(candidate_tree)
    candidate_file_before = file_sha256(candidate_path)
    global_context = read(r3_run / "context/global-context.json")
    freeze = read(r3_run / "authority/run-authority-freeze.json")
    goal = global_value(global_context, "GLOBAL::GOAL")
    intent = global_value(global_context, "GLOBAL::INTENT")
    decisions = global_value(global_context, "GLOBAL::DECISIONS")
    capability = global_value(global_context, "GLOBAL::PRODUCT_CAP")
    lineage = []
    for version in range(1, candidate["candidate_version"] + 1):
        root = candidate_tree / "versions" / f"{version:08d}"
        candidate_version = read(root / "candidate.json")
        lineage_value = read(root / "lineage.json")
        lineage.append({
            "candidate_version": version,
            "candidate_hash": candidate_version["candidate_hash"],
            "maturity": candidate_version["maturity"],
            "delta_id": lineage_value["delta_id"],
            "lineage_hash": lineage_value["lineage_hash"],
        })
    tree = executable_tree_identity(SKILL_ROOT)
    if not args.recorded_host_result:
        if args.authorization_scope != "AIPE_VNEXT_M2_R4_HOLISTIC_PRODUCT_CRITIC_FOCUSED_CORRECTIVE_02_ONLY":
            raise ValueError("FOCUSED_CORRECTIVE_AUTHORIZATION_MISMATCH")
        if args.authorized_call_count != 10:
            raise ValueError("FOCUSED_CORRECTIVE_AUTHORIZED_CALL_COUNT_MISMATCH")
        if args.frozen_executable_tree_hash != tree.tree_hash:
            raise ValueError("FROZEN_EXECUTABLE_TREE_HASH_MISMATCH")
        if run_id == "CRITIC::R4::20260829T100000Z":
            raise ValueError("HISTORICAL_CRITIC_RUN_IS_IMMUTABLE")
        if (WORKSPACE / "shadow/critic-runs" / run_dir).exists() or (WORKSPACE / "shadow/findings" / run_dir).exists():
            raise ValueError("CRITIC_RUN_ALREADY_EXISTS")
    contract_hash = canonical_hash({
        "policy": file_sha256(SKILL_ROOT / "policies/m2/r4-holistic-product-critic-policy-v1.yaml"),
        "contracts": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/critic/contracts.py"),
        "context": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/critic/context.py"),
        "runner": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/critic/runner.py"),
    })
    if args.recorded_host_result:
        host = RecordedCriticHost(read(args.recorded_host_result))
    else:
        identities = (args.provider_identity, args.model_identity, args.host_adapter_identity, args.host_adapter_version)
        if not all(identities) or not args.live_host_adapter or ":" not in args.live_host_adapter:
            raise ValueError("Live Critic Host requires provider/model/adapter identities")
        module_name, function_name = args.live_host_adapter.split(":", 1)
        executor = getattr(importlib.import_module(module_name), function_name)
        host = ExecutingCriticHost(
            executor, provider_identity=args.provider_identity, model_identity=args.model_identity,
            adapter_identity=args.host_adapter_identity, adapter_version=args.host_adapter_version,
        )
    runner = HolisticProductCriticRunner(host, critic_contract_hash=contract_hash)
    result = runner.run(
        critic_run_id=run_id, candidate_value=candidate, goal=goal,
        scope=intent.get("scope_names", []), accepted_decisions=decisions,
        authority_snapshot_ref={
            "snapshot_id": freeze["authority_snapshot_id"],
            "snapshot_hash": freeze["authority_snapshot_hash"],
            "freeze_id": freeze["run_authority_freeze_id"],
            "freeze_hash": freeze["freeze_hash"],
        },
        lineage_summary=lineage, capability_context=capability,
    )
    candidate_tree_after = tree_identity(candidate_tree)
    candidate_file_after = file_sha256(candidate_path)
    if candidate_tree_before != candidate_tree_after or candidate_file_before != candidate_file_after:
        raise RuntimeError("R3_CANDIDATE_MUTATED")
    prefix = f"shadow/critic-runs/{run_dir}"
    write(writer, f"{prefix}/input/critic-request.json", result["request"])
    write(writer, f"{prefix}/context/critic-context.json", result["request"]["context"])
    write(writer, f"{prefix}/host/raw-response.json", result["response"])
    if isinstance(host, ExecutingCriticHost) and host.last_evidence:
        write(writer, f"{prefix}/host/request.json", host.last_evidence["request"])
        write(writer, f"{prefix}/host/receipt.json", host.last_evidence["receipt"])
    write(writer, f"{prefix}/findings/finding-set.json", result["finding_set"])
    write(writer, f"{prefix}/run/critic-run.json", result["critic_run"])
    write(writer, f"{prefix}/evidence/candidate-immutability.json", {
        "candidate_path": str(candidate_path),
        "candidate_file_hash_pre": candidate_file_before,
        "candidate_file_hash_post": candidate_file_after,
        "candidate_tree_pre": candidate_tree_before.__dict__,
        "candidate_tree_post": candidate_tree_after.__dict__,
        "unchanged": True,
    })
    finding_store = FindingStore(WORKSPACE / "shadow/findings", policy)
    finding_store.publish(run_id, critic_run=result["critic_run"], finding_set=result["finding_set"])
    binding = {
        "schema_version": "AIPE_M2_R4_CRITIC_SHADOW_BINDING_V1",
        "binding_id": "M2_R4_HOLISTIC_PRODUCT_CRITIC_SHADOW_BINDING",
        "mode": "SHADOW",
        "authority_level": "NON_AUTHORITATIVE_REVIEW_FINDING",
        "activation_state": "NOT_ACTIVE",
        "lifecycle": "DRAFT",
        "critic_run_id": run_id,
        "critic_run_hash": result["critic_run"]["critic_run_hash"],
        "finding_set_hash": result["finding_set"]["finding_set_hash"],
        "candidate_identity": f"{candidate['candidate_id']}@{candidate['candidate_version']}",
        "candidate_hash": candidate["candidate_hash"],
        "critic_contract_hash": contract_hash,
        "critic_tree_hash": tree.tree_hash,
    }
    write(writer, "shadow/binding/r4-shadow-binding.json", binding)
    write(writer, f"{prefix}/evidence/run-result.json", {
        "status": "PASS", "critic_run_id": run_id,
        "candidate_identity": binding["candidate_identity"],
        "finding_count": result["finding_set"]["finding_count"],
        "finding_set_hash": result["finding_set"]["finding_set_hash"],
        "candidate_unchanged": True, "critic_tree_hash": tree.tree_hash,
        "real_host": isinstance(host, ExecutingCriticHost),
    })
    print(json.dumps({"status": "PASS", "critic_run_id": run_id, "finding_count": result["finding_set"]["finding_count"], "run_root": str(WORKSPACE / prefix), "critic_tree_hash": tree.tree_hash}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
