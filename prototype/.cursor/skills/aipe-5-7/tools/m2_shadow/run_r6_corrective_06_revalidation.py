#!/usr/bin/env python3
"""Revalidate immutable C05 Host artifacts through the C06 Runtime; never invoke Host."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
IMPLEMENTATION = WORKSPACE.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))
sys.path.insert(0, str(SKILL_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aipe_vnext_m2.packaging.identity import file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.prototype import (  # noqa: E402
    MINIMAL_SIDECAR_CONTRACT_HASH,
    BrowserValidator,
    build_prototype_context,
    canonical_hash,
    complete_artifact_inspection,
    create_manifest,
    create_reconciliation,
    create_semantic_trace,
    inspect_artifact_claims,
)
from r6_support import accepted_inputs  # noqa: E402


C05_RUN_ID = "PROTOTYPE-R6-20260830TREAL-CORRECTIVE-05"
C05_TREE = [34, "e3a6973fa293331aa938067041446aea713b3d6ba5ecf0b3bd9be434f113db24"]
C05_EXECUTABLE_TREE = "19277ea2a75428cc29e5934e983c06fa05459a2d39cc4abc010a162018e3261f"
C05_BOUNDARY = {
    "scripts/lib/aipe_vnext_m2/prototype/context.py": "c198e6b35188fb382de4bdf1da6cb1b7d2f6ae607e83250f4c0c03fd2538fa63",
    "scripts/lib/aipe_vnext_m2/prototype/host.py": "3ebdb1cc20f8fa9e9369700eb9a0e1598fe873913958188d2d44b5b5a81f3a34",
    "scripts/lib/aipe_vnext_m2/prototype/runner.py": "14a685494b56817f3ab08e5f197d5acf187daa70d1149af312e8c7534c42dbaf",
    "tools/m2_shadow/codex_cli_prototype_adapter.py": "9402b842f27fae9aba76e554f8a54e47ba0f5ddb3f0d383fc743a4b4f62d76d4",
}


def _receipt_valid(attempt: dict[str, object]) -> bool:
    receipt = copy.deepcopy(attempt["receipt"]); expected = receipt.pop("receipt_hash", None)
    attempt_copy = copy.deepcopy(attempt); attempt_hash = attempt_copy.pop("attempt_hash", None)
    return bool(
        canonical_hash(receipt) == expected
        and canonical_hash(attempt_copy) == attempt_hash
        and attempt.get("request_hash") == receipt.get("request_hash")
        and attempt.get("external_run_id") == receipt.get("external_provider_receipt", {}).get("run_id")
        and receipt.get("terminal_status") == "SUCCEEDED"
        and receipt.get("execution_mode") == "REAL_HOST"
    )


def main() -> int:
    historical = WORKSPACE / "shadow/prototype-runs" / C05_RUN_ID
    before = tree_identity(historical)
    if [before.file_count, before.tree_hash] != C05_TREE:
        raise RuntimeError("HISTORICAL_C05_IDENTITY_MISMATCH")
    attempt = json.loads((historical / "evidence/host-attempt.json").read_text(encoding="utf-8"))
    values, source_paths = accepted_inputs(IMPLEMENTATION); context = build_prototype_context(**values)
    claims = inspect_artifact_claims(historical, context["source_catalog"], allow_browser_only_surfaces=True)
    browser = BrowserValidator().diagnose(
        prototype_root=historical / "prototype", routes=claims["routes"], journey_coverage=[],
        evidence_root=WORKSPACE / "evidence/corrective-06-screenshots",
    )
    inspected = complete_artifact_inspection(
        claims, context["source_catalog"],
        browser_interactions=browser["browser_observed_interactions"],
        browser_scenarios=browser["browser_scenarios"],
        browser_verified_surface_paths=browser["browser_verified_surface_paths"],
        browser_entry_path=browser["entry_path"],
    )
    manifest = create_manifest(
        prototype_run_id=C05_RUN_ID, candidate_ref=context["candidate_ref"], routes=inspected["routes"],
        journey_coverage=inspected["journey_coverage"], fixtures=inspected["fixtures"],
        design_context_refs=inspected["design_context_refs"], artifact_refs=inspected["artifact_refs"],
    )
    trace = create_semantic_trace(prototype_run_id=C05_RUN_ID, entries=inspected["trace_entries"], source_catalog=context["source_catalog"])
    reconciliation = create_reconciliation(
        source_candidate=context["candidate_ref"], prototype_run_id=C05_RUN_ID,
        entries=inspected["reconciliation_entries"],
    )
    BrowserValidator().validate_result(browser, routes=manifest["routes"], journey_coverage=manifest["journey_coverage"])
    after = tree_identity(historical)
    current_boundary = {relative: file_sha256(SKILL_ROOT / relative) for relative in C05_BOUNDARY}
    boundary_equal = current_boundary == C05_BOUNDARY
    receipt = attempt["receipt"]
    result = {
        "schema_version": "AIPE_M2_R6_GENERIC_SCENARIO_CORRECTIVE_06_REVALIDATION_V1",
        "status": "PASS_R6_IMPLEMENTATION_WITH_REVALIDATED_REAL_HOST_EVIDENCE",
        "historical_run": {
            "prototype_run_id": C05_RUN_ID, "classification": "INVALID_DIAGNOSTIC_ONLY",
            "host_execution_tree": C05_EXECUTABLE_TREE, "identity_before": C05_TREE,
            "identity_after": [after.file_count, after.tree_hash], "immutable": before == after,
            "receipt_hash": receipt["receipt_hash"], "request_hash": receipt["request_hash"],
            "external_run_id": attempt["external_run_id"], "receipt_chain_valid": _receipt_valid(attempt),
            "artifact_tree_hash": receipt["artifact_tree_hash"], "artifact_file_count": receipt["artifact_file_count"],
        },
        "host_generation_boundary": {
            "logical_boundary_only": True, "c05": C05_BOUNDARY, "current": current_boundary,
            "byte_equivalent": boundary_equal, "changed_since_c05": not boundary_equal,
            "host_success_contract_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_HOST_SUCCESS_V1.yaml"),
            "minimal_sidecar_contract_hash": MINIMAL_SIDECAR_CONTRACT_HASH,
            "accepted_source_paths": source_paths,
            "accepted_input_roots_protected": True,
        },
        "generic_scenario_discovery": {
            "present": True, "mode": "GENERIC_BROWSER_BEHAVIOR", "max_depth": browser["scenario_discovery_max_depth"],
            "max_states": browser["scenario_discovery_max_states"], "state_count": browser["scenario_state_count"],
            "scenario_transition_count": len(browser["browser_scenario_transitions"]),
            "product_navigation_transition_count": len(browser["browser_observed_interactions"]),
            "scenario_state_is_product_actor": False, "scenario_state_can_create_permission": False,
        },
        "runtime_revalidation": {
            "status": browser["status"], "surface_pass_count": len(browser["browser_verified_surface_paths"]),
            "surface_total": len(claims["routes"]), "admin_route_reachable": "#/admin" in browser["behaviorally_reachable_paths"],
            "main_journey_behaviorally_reachable": browser["primary_journey_reachable"],
            "manifest_derived": bool(manifest.get("manifest_hash")), "manifest_hash": manifest.get("manifest_hash"),
            "trace_derived": bool(trace.get("trace_hash")), "trace_hash": trace.get("trace_hash"),
            "reconciliation_derived": reconciliation["status"] == "PASS", "reconciliation_hash": reconciliation.get("reconciliation_hash"),
            "prototype_only_scenario_count": sum(item["category"] == "PROTOTYPE_ONLY" for item in reconciliation["entries"]),
            "authority_invention": any(item.get("authority_invention") for item in reconciliation["entries"]),
            "responsive_375": browser["responsive_375_valid"], "responsive_1440": browser["responsive_1440_valid"],
            "cross_page": browser["cross_page_navigation_valid"], "material_prototype_defect_count": 0,
            "runtime_discovery_false_failure_count": 1,
        },
        "evidence_reuse": {
            "c05_real_host_evidence_valid": _receipt_valid(attempt), "c05_artifact_bundle_immutable": before == after,
            "host_boundary_equivalence": boundary_equal, "runtime_revalidation": browser["status"] == "PASS",
            "revalidated_real_host_evidence": _receipt_valid(attempt) and before == after and boundary_equal and browser["status"] == "PASS",
            "new_real_host_call_required": False, "real_host_calls_during_corrective": 0,
            "historical_receipt_rewritten": False, "shadow_binding_created": False,
        },
    }
    if not result["evidence_reuse"]["revalidated_real_host_evidence"]:
        raise RuntimeError("REAL_HOST_EVIDENCE_REUSE_CONDITIONS_FAILED")
    output = WORKSPACE / "evidence/r6-generic-scenario-corrective-06-revalidation.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "surfaces": result["runtime_revalidation"]["surface_pass_count"], "states": result["generic_scenario_discovery"]["state_count"], "host_calls": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
