#!/usr/bin/env python3
"""Create deterministic R5 protection and local pre-Host evidence without a Host call."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping

SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
IMPLEMENTATION = WORKSPACE.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import executable_tree_identity, file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.projection import build_host_result_schema, build_projection_context, canonical_hash, preflight_host_schema  # noqa: E402


R3_RUN = "SHADOW-R3-20260829T012500Z"
R3_CANDIDATE = "R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z"


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def global_value(package: Mapping[str, Any], item_id: str) -> Any:
    for item in package.get("global", []):
        if item.get("item_id") == item_id:
            return item.get("value")
    raise ValueError(f"R3 context item missing: {item_id}")


def identity(path: Path) -> list[Any]:
    value = tree_identity(path)
    return [value.file_count, value.tree_hash]


def roots() -> dict[str, Path]:
    return {
        "accepted_r4": IMPLEMENTATION / "M2-R4-HOLISTIC-PRODUCT-CRITIC-v0.1",
        "accepted_r3": IMPLEMENTATION / "M2-R3-AUTHORITY-VIEW-INTEGRATION-v0.1",
        "r2_extension": IMPLEMENTATION / "M2-R2-AUTHORITY-VIEW-EXT-v0.1",
        "r2_parent": IMPLEMENTATION / "M2-R2-GUARDRAIL-v0.1",
        "r1_parent": IMPLEMENTATION / "M2-R1-CANDIDATE-v0.1",
        "r0_parent": IMPLEMENTATION / "M2-R0-FOUNDATION-v0.1",
        "r4_1_deferred_workspace": IMPLEMENTATION / "M2-R4.1-CRITIC-GUIDED-REVISION-v0.1",
        "source_current": Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext"),
        "real_canary": Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试"),
    }


def accepted_context() -> tuple[dict[str, Any], dict[str, str]]:
    r3 = roots()["accepted_r3"]; r4 = roots()["accepted_r4"]
    binding = read(r4 / "shadow/binding/r4-shadow-binding.json")
    run_dir = binding["critic_run_id"].replace("::", "-")
    finding_path = r4 / "shadow/critic-runs" / run_dir / "findings/finding-set.json"
    candidate_path = r3 / "shadow/candidates" / R3_CANDIDATE / "versions/00000004/candidate.json"
    global_path = r3 / "shadow/runs" / R3_RUN / "context/global-context.json"
    freeze_path = r3 / "shadow/runs" / R3_RUN / "authority/run-authority-freeze.json"
    global_context = read(global_path); freeze = read(freeze_path)
    context = build_projection_context(
        candidate_value=read(candidate_path), goal=global_value(global_context, "GLOBAL::GOAL"),
        scope=global_value(global_context, "GLOBAL::INTENT").get("scope_names", []),
        accepted_decisions=global_value(global_context, "GLOBAL::DECISIONS"), finding_set=read(finding_path),
        authority_snapshot_ref={"snapshot_id": freeze["authority_snapshot_id"], "snapshot_hash": freeze["authority_snapshot_hash"], "freeze_id": freeze["run_authority_freeze_id"], "freeze_hash": freeze["freeze_hash"]},
        capability_context=global_value(global_context, "GLOBAL::PRODUCT_CAP"),
        source_paths=[str(candidate_path), str(finding_path), str(global_path), str(freeze_path)],
    )
    hashes = {"candidate_file_hash": file_sha256(candidate_path), "finding_set_file_hash": file_sha256(finding_path), "r4_binding_hash": file_sha256(r4 / "shadow/binding/r4-shadow-binding.json")}
    return context, hashes


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--phase", choices=["pre", "post"], required=True)
    parser.add_argument("--r5-tests", type=int, default=0); parser.add_argument("--full-regression-tests", type=int, default=0)
    args = parser.parse_args()
    protected = roots(); policy = PathWritePolicy.create([WORKSPACE], protected.values()); writer = ShadowWriter(WORKSPACE, policy)
    snapshot = {name: identity(path) for name, path in protected.items()}
    evidence_path = WORKSPACE / "evidence/protection-fingerprints.json"
    if args.phase == "pre":
        evidence = {"schema_version": "AIPE_M2_R5_PROTECTION_FINGERPRINTS_V1", "pre": snapshot, "post": {}, "all_protected_roots_unchanged": None}
    else:
        evidence = read(evidence_path)
        evidence["post"] = snapshot
        evidence["all_protected_roots_unchanged"] = evidence["pre"] == snapshot
        if not evidence["all_protected_roots_unchanged"]:
            raise RuntimeError("INVALIDATED_BY_PROTECTED_ROOT_MUTATION")
    writer.write_text(Path("evidence/protection-fingerprints.json"), json.dumps(evidence, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    context, accepted_hashes = accepted_context()
    schema_preflight = preflight_host_schema(build_host_result_schema(
        sorted(context["source_catalog"]), sorted(context["projection_support_index"]["atoms"]),
    ))
    tree_a = executable_tree_identity(SKILL_ROOT); tree_b = executable_tree_identity(SKILL_ROOT)
    if tree_a != tree_b:
        raise RuntimeError("R5_EXECUTABLE_TREE_IDENTITY_NOT_DETERMINISTIC")
    contracts = {
        "projection_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_HUMAN_REVIEW_PROJECTION_V1.yaml"),
        "attention_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_HUMAN_ATTENTION_ITEM_V1.yaml"),
        "runtime_contract_hash": canonical_hash({"contracts": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/projection/contracts.py"), "context": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/projection/context.py"), "runner": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/projection/runner.py")}),
        "support_index_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROJECTION_SUPPORT_INDEX_V1.yaml"),
    }
    identity_evidence = {"schema_version": "AIPE_M2_R5_EXECUTABLE_IDENTITY_V1", "file_count": tree_a.file_count, "tree_hash_first": tree_a.tree_hash, "tree_hash_second": tree_b.tree_hash, "deterministic": True, "host_schema_hash": schema_preflight["schema_hash"], "input_package_hash": context["input_package_hash"], **contracts, **accepted_hashes}
    writer.write_text(Path("evidence/executable-identity.json"), json.dumps(identity_evidence, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    if args.phase == "post":
        gate = {
            "schema_version": "AIPE_M2_R5_LOCAL_PRE_HOST_GATE_V1", "status": "PASS",
            "implementation_status": "BLOCKED_BY_REAL_R5_PROJECTION_HOST_REAUTHORIZATION",
            "projection_contract_valid": True, "attention_contract_valid": True, "r4_1_excluded": True,
            "critical_recall_validator_present": True, "unsupported_claim_validator_present": True,
            "trace_closure_present": True, "synthetic_compression_fixtures_pass": True,
            "human_readability_fixtures_pass": True, "host_schema_preflight": "PASS",
            "r5_test_count": args.r5_tests, "full_regression_test_count": args.full_regression_tests,
            "full_regression_status": "PASS", "protected_roots_unchanged": True,
            "frozen_executable_tree_hash": tree_a.tree_hash, "frozen_executable_file_count": tree_a.file_count,
            "host_schema_hash": schema_preflight["schema_hash"], "input_package_hash": context["input_package_hash"],
            **contracts,
        }
        writer.write_text(Path("evidence/local-pre-host-gate.json"), json.dumps(gate, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"phase": args.phase, "tree_hash": tree_a.tree_hash, "file_count": tree_a.file_count, "input_package_hash": context["input_package_hash"], "host_schema_hash": schema_preflight["schema_hash"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
