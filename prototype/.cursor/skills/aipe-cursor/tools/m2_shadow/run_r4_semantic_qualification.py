#!/usr/bin/env python3
"""Run nine live semantic controls on one frozen R4 executable tree."""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
sys.path.insert(0, str(SKILL_ROOT))
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.critic import ExecutingCriticHost, HolisticProductCriticRunner, canonical_hash, evaluate_fixture_findings  # noqa: E402
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import executable_tree_identity, file_sha256  # noqa: E402
from tests.m2.r4_fixtures import DEFECT_CASES, GOOD_CASE, context_args, fixture_manifest  # noqa: E402


AUTHORIZATION_SCOPE = "AIPE_VNEXT_M2_R4_HOLISTIC_PRODUCT_CRITIC_FOCUSED_CORRECTIVE_02_ONLY"
ORACLE_KEYS = {
    "fixture-defect-manifest", "expected_finding", "expected_category", "expected_scope",
    "expected_problem", "expected_semantic_family", "expected_affected_refs",
    "expected_signal_summary", "golden_answer", "mutation_refs", "required_scope_refs",
    "acceptable_adjacent_categories", "semantic_subject_refs", "semantic_subject_terms",
    "plausible_severities",
}


def write(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-host-adapter", required=True)
    parser.add_argument("--provider-identity", required=True)
    parser.add_argument("--model-identity", required=True)
    parser.add_argument("--host-adapter-identity", required=True)
    parser.add_argument("--host-adapter-version", required=True)
    parser.add_argument("--frozen-executable-tree-hash", required=True)
    parser.add_argument("--authorization-scope", required=True)
    parser.add_argument("--authorized-call-count", type=int, required=True)
    parser.add_argument("--qualification-id")
    args = parser.parse_args()
    if args.authorization_scope != AUTHORIZATION_SCOPE or args.authorized_call_count != 10:
        raise ValueError("FOCUSED_CORRECTIVE_AUTHORIZATION_MISMATCH")
    tree = executable_tree_identity(SKILL_ROOT)
    if tree.tree_hash != args.frozen_executable_tree_hash:
        raise ValueError("FROZEN_EXECUTABLE_TREE_HASH_MISMATCH")
    module_name, function_name = args.live_host_adapter.split(":", 1)
    executor = getattr(importlib.import_module(module_name), function_name)
    contract_hash = canonical_hash({
        "policy": file_sha256(SKILL_ROOT / "policies/m2/r4-holistic-product-critic-policy-v1.yaml"),
        "contracts": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/critic/contracts.py"),
        "context": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/critic/context.py"),
        "runner": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/critic/runner.py"),
    })
    qualification_id = args.qualification_id or datetime.now(timezone.utc).strftime("R4-SEMANTIC-%Y%m%dT%H%M%SZ")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", qualification_id):
        raise ValueError("UNSAFE_QUALIFICATION_ID")
    qualification_root = WORKSPACE / "shadow/semantic-qualification" / qualification_id
    if qualification_root.exists():
        raise ValueError("SEMANTIC_QUALIFICATION_ALREADY_EXISTS")
    policy = PathWritePolicy.create([WORKSPACE], [])
    writer = ShadowWriter(WORKSPACE, policy)
    cases = [GOOD_CASE, *DEFECT_CASES]
    results = []
    for index, case in enumerate(cases, 1):
        run_id = f"CRITIC::R4::SEMANTIC::{qualification_id}::{index:02d}"
        case_context = context_args(case=case)
        host = ExecutingCriticHost(
            executor, provider_identity=args.provider_identity, model_identity=args.model_identity,
            adapter_identity=args.host_adapter_identity, adapter_version=args.host_adapter_version,
        )
        result = HolisticProductCriticRunner(host, critic_contract_hash=contract_hash).run(
            critic_run_id=run_id, **case_context
        )
        if not host.last_evidence:
            raise RuntimeError("REAL_HOST_EVIDENCE_MISSING")
        request_text = json.dumps(host.last_evidence["request"], ensure_ascii=False, sort_keys=True)
        leakage = sorted(key for key in ORACLE_KEYS if key in request_text)
        if leakage:
            raise RuntimeError(f"TEST_ORACLE_LEAKED_TO_HOST:{leakage[0]}")
        evaluation = evaluate_fixture_findings(
            result["finding_set"]["findings"],
            max_severe_findings=0 if case == GOOD_CASE else None,
            oracle=None if case == GOOD_CASE else fixture_manifest(case),
            product_structure=case_context["candidate_value"],
        )
        prefix = f"shadow/semantic-qualification/{qualification_id}/{index:02d}-{case}"
        write(writer, f"{prefix}/host/request.json", host.last_evidence["request"])
        write(writer, f"{prefix}/host/raw-response.json", host.last_evidence["response"])
        write(writer, f"{prefix}/host/receipt.json", host.last_evidence["receipt"])
        write(writer, f"{prefix}/findings/finding-set.json", result["finding_set"])
        write(writer, f"{prefix}/run/critic-run.json", result["critic_run"])
        write(writer, f"{prefix}/oracle/fixture-defect-manifest.json", {} if case == GOOD_CASE else fixture_manifest(case))
        write(writer, f"{prefix}/evidence/semantic-evaluation.json", evaluation)
        host_recognition = (
            ("COHERENT" if evaluation["status"] == "PASS" else "NOT_COHERENT")
            if case == GOOD_CASE
            else evaluation["host_semantic_recognition"]
        )
        results.append({
            "case": case,
            "run_id": run_id,
            "host_semantic_recognition": host_recognition,
            "machine_evaluator_result": evaluation["status"],
            "machine_classification": evaluation["classification"],
            "status": evaluation["status"],
            "finding_count": result["finding_set"]["finding_count"],
            "oracle_absent_from_host_request": True,
        })
        if case == GOOD_CASE and evaluation["status"] != "PASS":
            break
    summary = {
        "schema_version": "AIPE_M2_R4_SEMANTIC_QUALIFICATION_V1",
        "qualification_id": qualification_id,
        "frozen_executable_tree_hash": tree.tree_hash,
        "call_count": len(results),
        "product_binding_target": False,
        "cases": results,
        "status": "PASS" if all(item["status"] == "PASS" for item in results) else "FAIL",
    }
    write(writer, f"shadow/semantic-qualification/{qualification_id}/qualification-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if summary["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
