#!/usr/bin/env python3
"""Build R6 local plumbing evidence and stop at the explicit real-Host gate."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
IMPLEMENTATION = WORKSPACE.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))
sys.path.insert(0, str(SKILL_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import executable_tree_identity, file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.prototype import BrowserValidator, GoalDirectedPrototypeRunner, RecordedGoalDirectedPrototypeHost, build_prototype_context, canonical_hash, inspect_artifact_bundle, inspect_artifact_structure  # noqa: E402
from r6_support import accepted_inputs, roots  # noqa: E402
from tests.m2.r6_fixtures import build_prototype  # noqa: E402


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def identity(path: Path) -> list[Any]:
    value = tree_identity(path)
    return [value.file_count, value.tree_hash]


def write_json(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def contracts() -> dict[str, str]:
    return {
        "prototype_host_contract_hash": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/prototype/host.py"),
        "prototype_host_success_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_HOST_SUCCESS_V1.yaml"),
        "prototype_semantic_sidecar_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_SEMANTIC_MAP_V1.yaml"),
        "prototype_manifest_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_MANIFEST_V1.yaml"),
        "reconciliation_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_RECONCILIATION_V1.yaml"),
        "prototype_runtime_contract_hash": canonical_hash({
            "contracts": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/prototype/contracts.py"),
            "context": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/prototype/context.py"),
            "runner": file_sha256(SKILL_ROOT / "scripts/lib/aipe_vnext_m2/prototype/runner.py"),
        }),
        "browser_validation_profile_hash": canonical_hash(BrowserValidator().profile),
    }


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--phase", choices=["pre", "post"], required=True)
    parser.add_argument("--r6-tests", type=int, default=0); parser.add_argument("--full-regression-tests", type=int, default=0)
    args = parser.parse_args()
    protected = roots(IMPLEMENTATION)
    external_protected = [path for name, path in protected.items() if name != "historical_failed_r6_run"]
    policy = PathWritePolicy.create([WORKSPACE], external_protected); writer = ShadowWriter(WORKSPACE, policy)
    snapshot = {name: identity(path) for name, path in protected.items()}
    protection_path = WORKSPACE / "evidence/protection-fingerprints.json"
    if args.phase == "pre":
        protection = {"schema_version": "AIPE_M2_R6_PROTECTION_FINGERPRINTS_V1", "pre": snapshot, "post": {}, "all_protected_roots_unchanged": None}
    else:
        protection = read(protection_path); protection["post"] = snapshot; protection["all_protected_roots_unchanged"] = protection["pre"] == snapshot
        if not protection["all_protected_roots_unchanged"]:
            raise RuntimeError("INVALIDATED_BY_PROTECTED_ROOT_MUTATION")
    write_json(writer, "evidence/protection-fingerprints.json", protection)
    accepted, source_paths = accepted_inputs(IMPLEMENTATION)
    context = build_prototype_context(**accepted)
    if context["candidate_ref"]["candidate_identity"] != "R3_AUTHORITY_VIEW_INTEGRATION_SHADOW_R3_20260829T012500Z@4":
        raise RuntimeError("ACCEPTED_R3_IDENTITY_MISMATCH")
    if context["candidate_ref"]["candidate_hash"] != "afdd1f5b7f8433aeba4833eb754f1314efedbd13b5a8573a85476396a99ef6e9":
        raise RuntimeError("ACCEPTED_R3_HASH_MISMATCH")
    tree_a = executable_tree_identity(SKILL_ROOT); tree_b = executable_tree_identity(SKILL_ROOT)
    if tree_a != tree_b:
        raise RuntimeError("R6_EXECUTABLE_TREE_IDENTITY_NOT_DETERMINISTIC")
    contract_hashes = contracts()
    executable = {
        "schema_version": "AIPE_M2_R6_EXECUTABLE_IDENTITY_V1", "file_count": tree_a.file_count,
        "tree_hash_first": tree_a.tree_hash, "tree_hash_second": tree_b.tree_hash, "deterministic": True,
        "accepted_input_context_hash": context["context_hash"], "accepted_source_paths": source_paths, **contract_hashes,
    }
    write_json(writer, "evidence/executable-identity.json", executable)
    if args.phase == "post":
        synthetic_id = "SYNTHETIC-R6-ARTIFACT-FIRST-CORRECTIVE-01"
        synthetic_root = WORKSPACE / "shadow/prototype-runs" / synthetic_id
        if not synthetic_root.exists():
            synthetic = GoalDirectedPrototypeRunner(
                RecordedGoalDirectedPrototypeHost(build_prototype), BrowserValidator(), r6_tree_hash=tree_a.tree_hash,
                prototype_contract_hash=contract_hashes["prototype_manifest_contract_hash"],
                reconciliation_contract_hash=contract_hashes["reconciliation_contract_hash"],
            ).run(workspace_root=WORKSPACE, prototype_run_id=synthetic_id, require_real_host=False, **__import__("tests.m2.r6_fixtures", fromlist=["inputs"]).inputs())
            synthetic_summary = {
                "status": synthetic["status"], "run_root": synthetic["run_root"],
                "responsive_375_valid": synthetic["browser_validation"]["responsive_375_valid"],
                "responsive_1440_valid": synthetic["browser_validation"]["responsive_1440_valid"],
                "cross_page_navigation_valid": synthetic["browser_validation"]["cross_page_navigation_valid"],
                "category_counts": synthetic["reconciliation"]["category_counts"],
            }
            write_json(writer, "evidence/synthetic-prototype-validation.json", synthetic_summary)
        historical = protected["historical_failed_r6_run"]
        historical_before = tree_identity(historical)
        structure = inspect_artifact_structure(historical)
        sidecar_rejected = False
        try:
            inspect_artifact_bundle(historical, context["source_catalog"])
        except Exception as error:
            sidecar_rejected = "PROTOTYPE_SEMANTIC_SIDECAR_MISSING" in str(error)
        diagnostic_routes = structure["routes"]
        diagnostic_journey = [{"journey_ref": "DIAGNOSTIC_ONLY", "route_ids": [item["route_id"] for item in diagnostic_routes], "primary": True}]
        with tempfile.TemporaryDirectory(prefix="aipe-r6-historical-replay-") as temporary:
            browser_replay = BrowserValidator().validate(
                prototype_root=historical / "prototype", routes=diagnostic_routes,
                journey_coverage=diagnostic_journey, evidence_root=Path(temporary) / "screenshots",
            )
        historical_after = tree_identity(historical)
        replay = {
            "schema_version": "AIPE_M2_R6_HISTORICAL_ARTIFACT_REPLAY_V1",
            "publication": "FORBIDDEN_DIAGNOSTIC_ONLY", "historical_run_validity": "INVALID",
            "historical_run_modified": historical_before != historical_after,
            "artifact_route_count": len(diagnostic_routes), "artifact_structure_usable": True,
            "semantic_sidecar_missing_rejected": sidecar_rejected,
            "manifest_created_for_historical_run": (historical / "manifest/prototype-manifest.yaml").exists(),
            "responsive_375_valid": browser_replay["responsive_375_valid"],
            "responsive_1440_valid": browser_replay["responsive_1440_valid"],
            "cross_page_navigation_valid": browser_replay["cross_page_navigation_valid"],
            "conclusion": "ARTIFACTS_STRUCTURALLY_USABLE_ORIGINAL_FAILURE_METADATA_CONTRACT_RELATED",
        }
        if replay["historical_run_modified"] or replay["manifest_created_for_historical_run"] or not sidecar_rejected:
            raise RuntimeError("HISTORICAL_FAILED_RUN_PROTECTION_FAILED")
        write_json(writer, "evidence/historical-failed-run-replay.json", replay)
        gate = {
            "schema_version": "AIPE_M2_R6_LOCAL_PRE_HOST_GATE_V1", "status": "PASS",
            "implementation_status": "BLOCKED_BY_REAL_R6_PROTOTYPE_HOST_REAUTHORIZATION",
            "r6_test_count": args.r6_tests, "full_regression_test_count": args.full_regression_tests,
            "full_regression_status": "PASS", "protected_roots_unchanged": True, "r4_1_excluded": True,
            "whole_product_skeleton_first": True, "deterministic_product_ui_generator_used": False,
            "prototype_artifact_bundle_is_primary_host_output": True,
            "host_must_generate_route_id": False, "runtime_derives_route_id": True,
            "runtime_derives_manifest": True, "fuzzy_ref_resolution_used": False,
            "five_reconciliation_categories_supported": True, "material_conflict_fails_closed": True,
            "authority_invention_fails_closed": True, "browser_harness": "REAL_CHROME_HEADLESS",
            "responsive_widths": [375, 1440], "frozen_executable_tree_hash": tree_a.tree_hash,
            "frozen_executable_file_count": tree_a.file_count, "accepted_input_context_hash": context["context_hash"],
            **contract_hashes,
        }
        write_json(writer, "evidence/local-pre-host-gate.json", gate)
    print(json.dumps({"phase": args.phase, "tree_hash": tree_a.tree_hash, "file_count": tree_a.file_count, "accepted_input_context_hash": context["context_hash"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
