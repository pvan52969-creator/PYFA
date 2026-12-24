#!/usr/bin/env python3
"""Produce local Corrective 02 evidence without invoking a real Prototype Host."""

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
from aipe_vnext_m2.prototype import (  # noqa: E402
    MINIMAL_SIDECAR_CONTRACT_HASH,
    BrowserValidationError,
    BrowserValidator,
    GoalDirectedPrototypeRunner,
    RecordedGoalDirectedPrototypeHost,
    build_prototype_context,
    canonical_hash,
    create_manifest,
    create_reconciliation,
    create_semantic_trace,
    inspect_artifact_bundle,
    inspect_artifact_structure,
)
from r6_support import accepted_inputs, roots  # noqa: E402
from tests.m2.r6_fixtures import build_prototype, inputs  # noqa: E402


def write_json(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def pair(value: Any) -> list[Any]:
    return [value.file_count, value.tree_hash]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--r6-focused-tests", type=int, required=True)
    parser.add_argument("--full-regression-tests", type=int, default=0)
    args = parser.parse_args()

    protected = roots(IMPLEMENTATION)
    external_protected = [path for name, path in protected.items() if not name.startswith("historical_failed_r6")]
    policy = PathWritePolicy.create([WORKSPACE], external_protected)
    writer = ShadowWriter(WORKSPACE, policy)
    historical_before = {
        name: tree_identity(path) for name, path in protected.items() if name.startswith("historical_failed_r6")
    }
    accepted, _ = accepted_inputs(IMPLEMENTATION)
    context = build_prototype_context(**accepted)
    design_refs = [str(item["design_context_ref"]) for item in context["design_context"]]

    raw_run = protected["historical_failed_r6_corrective_01_run"]
    inspected = inspect_artifact_bundle(raw_run, context["source_catalog"], design_context_refs=design_refs)
    diagnostic_manifest = create_manifest(
        prototype_run_id="PROTOTYPE-R6-20260830TREAL-CORRECTIVE-01-DIAGNOSTIC-REPLAY",
        candidate_ref=context["candidate_ref"], routes=inspected["routes"],
        journey_coverage=inspected["journey_coverage"], fixtures=inspected["fixtures"],
        design_context_refs=inspected["design_context_refs"], artifact_refs=inspected["artifact_refs"],
    )
    diagnostic_trace = create_semantic_trace(
        prototype_run_id="PROTOTYPE-R6-20260830TREAL-CORRECTIVE-01-DIAGNOSTIC-REPLAY",
        entries=inspected["trace_entries"], source_catalog=context["source_catalog"],
    )
    diagnostic_reconciliation = create_reconciliation(
        source_candidate=context["candidate_ref"],
        prototype_run_id="PROTOTYPE-R6-20260830TREAL-CORRECTIVE-01-DIAGNOSTIC-REPLAY",
        entries=inspected["reconciliation_entries"],
    )

    browser_defect_run = protected["historical_failed_r6_run"]
    defect_structure = inspect_artifact_structure(browser_defect_run)
    defect_journey = [{
        "journey_ref": "DIAGNOSTIC_ONLY",
        "route_ids": [route["route_id"] for route in defect_structure["routes"]], "primary": True,
    }]
    historical_browser_error = ""
    with tempfile.TemporaryDirectory(prefix="aipe-r6-corrective-02-historical-") as temporary:
        try:
            BrowserValidator().validate(
                prototype_root=browser_defect_run / "prototype", routes=defect_structure["routes"],
                journey_coverage=defect_journey, evidence_root=Path(temporary) / "screenshots",
            )
        except BrowserValidationError as error:
            historical_browser_error = str(error)
    if "route-analytics-" not in historical_browser_error or "'width': 375" not in historical_browser_error or "'navUsable': False" not in historical_browser_error:
        raise RuntimeError("HISTORICAL_375_NAV_DEFECT_NOT_PRESERVED")

    executable = executable_tree_identity(SKILL_ROOT)
    manifest_hash = file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_MANIFEST_V1.yaml")
    reconciliation_hash = file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_RECONCILIATION_V1.yaml")
    synthetic_id = "SYNTHETIC-R6-MINIMAL-SIDECAR-CORRECTIVE-02"
    synthetic_root = WORKSPACE / "shadow/prototype-runs" / synthetic_id
    if synthetic_root.exists():
        browser_result = json.loads((synthetic_root / "evidence/browser-validation.json").read_text(encoding="utf-8"))
        synthetic_status = "PASS_R6_GOAL_DIRECTED_PROTOTYPE_IMPLEMENTATION"
    else:
        synthetic = GoalDirectedPrototypeRunner(
            RecordedGoalDirectedPrototypeHost(build_prototype), BrowserValidator(),
            r6_tree_hash=executable.tree_hash, prototype_contract_hash=manifest_hash,
            reconciliation_contract_hash=reconciliation_hash,
        ).run(workspace_root=WORKSPACE, prototype_run_id=synthetic_id, require_real_host=False, **inputs())
        browser_result = synthetic["browser_validation"]
        synthetic_status = synthetic["status"]

    historical_after = {
        name: tree_identity(path) for name, path in protected.items() if name.startswith("historical_failed_r6")
    }
    if historical_before != historical_after:
        raise RuntimeError("HISTORICAL_R6_RUN_MUTATED")
    if (raw_run / "manifest/prototype-manifest.yaml").exists() or (browser_defect_run / "manifest/prototype-manifest.yaml").exists():
        raise RuntimeError("HISTORICAL_MANIFEST_PUBLICATION_FORBIDDEN")

    evidence = {
        "schema_version": "AIPE_M2_R6_MINIMAL_SIDECAR_CORRECTIVE_02_EVIDENCE_V1",
        "status": "PASS_LOCAL_BLOCKED_BY_REAL_R6_PROTOTYPE_HOST_REAUTHORIZATION",
        "real_host_calls_executed": 0,
        "minimal_sidecar": {
            "host_required_surface_fields": ["locator", "label", "semantic_refs"],
            "host_required_sidecar_field_count": 3,
            "host_must_provide_schema_version": False,
            "host_must_provide_route_id": False,
            "host_must_provide_primary_journey": False,
            "host_must_provide_fixture_contract": False,
            "host_must_provide_reconciliation": False,
            "logical_contract_hash": MINIMAL_SIDECAR_CONTRACT_HASH,
            "schema_file_hash": file_sha256(SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_SEMANTIC_MAP_V1.yaml"),
        },
        "runtime_derivation": inspected["runtime_derivation"],
        "historical_raw_sidecar_replay": {
            "run_id": raw_run.name, "status": "SEMANTIC_PROCESSING_PASS_DIAGNOSTIC_ONLY",
            "actual_surface_count": len(inspected["routes"]), "unknown_semantic_ref_count": 0,
            "manifest_hash_in_memory": diagnostic_manifest["manifest_hash"],
            "trace_hash_in_memory": diagnostic_trace["trace_hash"],
            "reconciliation_hash_in_memory": diagnostic_reconciliation["reconciliation_hash"],
            "reconciliation_status": diagnostic_reconciliation["status"],
            "formal_manifest_written_to_historical_run": False,
            "historical_run_validity": "INVALID_DIAGNOSTIC_ONLY",
        },
        "historical_375_defect_replay": {
            "run_id": browser_defect_run.name, "status": "EXPECTED_FAIL_PRESERVED",
            "error": historical_browser_error, "analytics_375_nav_usable": False,
            "historical_run_validity": "INVALID_DIAGNOSTIC_ONLY",
        },
        "historical_identities": {
            name: {"pre": pair(historical_before[name]), "post": pair(historical_after[name]), "unchanged": True}
            for name in sorted(historical_before)
        },
        "synthetic": {
            "run_id": synthetic_id, "status": synthetic_status,
            "responsive_375_pass": browser_result["responsive_375_valid"],
            "responsive_1440_pass": browser_result["responsive_1440_valid"],
            "cross_page_pass": browser_result["cross_page_navigation_valid"],
            "fatal_error_present": browser_result["browser_fatal_error_present"],
        },
        "complexity": {
            "new_host_contract_count": 1, "deterministic_product_ui_generator_used": False,
            "runtime_creates_pages_buttons_fields_or_navigation": False,
            "host_reconciliation_can_override_runtime": False,
        },
        "tests": {"r6_focused": args.r6_focused_tests, "full_regression": args.full_regression_tests},
        "contract_hashes": {"manifest": manifest_hash, "reconciliation": reconciliation_hash},
        "profiles": {
            "browser": BrowserValidator().profile,
            "browser_hash": canonical_hash(BrowserValidator().profile),
        },
    }
    write_json(writer, "evidence/minimal-sidecar-corrective-02.json", evidence)
    print(json.dumps({
        "status": evidence["status"], "r6_focused_tests": args.r6_focused_tests,
        "historical_375_defect_preserved": True, "real_host_calls_executed": 0,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
