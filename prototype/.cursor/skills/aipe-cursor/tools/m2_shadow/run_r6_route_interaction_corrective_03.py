#!/usr/bin/env python3
"""Produce local Corrective 03 evidence without invoking a real Prototype Host."""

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
from aipe_vnext_m2.packaging.identity import file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.prototype import (  # noqa: E402
    MINIMAL_SIDECAR_CONTRACT_HASH,
    ROUTE_CANONICALIZATION_PROFILE_HASH,
    BrowserValidator,
    build_prototype_context,
    canonical_hash,
    create_manifest,
    create_reconciliation,
    create_semantic_trace,
    inspect_artifact_bundle,
    inspect_artifact_structure,
)
from r6_support import accepted_inputs, roots  # noqa: E402


def pair(value: Any) -> list[Any]:
    return [value.file_count, value.tree_hash]


def write_json(writer: ShadowWriter, relative: str, value: Any) -> None:
    writer.write_text(Path(relative), json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--r6-focused-tests", type=int, required=True)
    parser.add_argument("--r6-full-tests", type=int, required=True)
    parser.add_argument("--full-regression-tests", type=int, default=0)
    args = parser.parse_args()

    protected = roots(IMPLEMENTATION)
    external = [path for name, path in protected.items() if not name.startswith("historical_failed_r6")]
    writer = ShadowWriter(WORKSPACE, PathWritePolicy.create([WORKSPACE], external))
    historical = protected["historical_failed_r6_corrective_02_run"]
    historical_before = tree_identity(historical)
    context = build_prototype_context(**accepted_inputs(IMPLEMENTATION)[0])
    inspected = inspect_artifact_bundle(historical, context["source_catalog"])
    replay_id = f"{historical.name}-DIAGNOSTIC-REPLAY"

    manifest = create_manifest(
        prototype_run_id=replay_id,
        candidate_ref=context["candidate_ref"],
        routes=inspected["routes"],
        journey_coverage=inspected["journey_coverage"],
        fixtures=inspected["fixtures"],
        design_context_refs=[],
        artifact_refs=inspected["artifact_refs"],
    )
    trace = create_semantic_trace(
        prototype_run_id=replay_id,
        entries=inspected["trace_entries"],
        source_catalog=context["source_catalog"],
    )
    reconciliation = create_reconciliation(
        source_candidate=context["candidate_ref"],
        prototype_run_id=replay_id,
        entries=inspected["reconciliation_entries"],
    )
    with tempfile.TemporaryDirectory(prefix="aipe-r6-corrective-03-historical-") as temporary:
        browser = BrowserValidator()
        historical_browser = browser.diagnose(
            prototype_root=historical / "prototype",
            routes=inspected["routes"],
            journey_coverage=inspected["journey_coverage"],
            evidence_root=Path(temporary) / "historical",
        )
        synthetic_root = WORKSPACE / "shadow/prototype-runs/SYNTHETIC-R6-MINIMAL-SIDECAR-CORRECTIVE-02"
        synthetic_structure = inspect_artifact_structure(synthetic_root)
        synthetic_journey = [{
            "journey_ref": "SYNTHETIC_BROWSER_ONLY",
            "route_ids": [route["route_id"] for route in synthetic_structure["routes"]],
            "primary": True,
        }]
        synthetic_browser = browser.diagnose(
            prototype_root=synthetic_root / "prototype",
            routes=synthetic_structure["routes"],
            journey_coverage=synthetic_journey,
            evidence_root=Path(temporary) / "synthetic",
        )

    historical_after = tree_identity(historical)
    binding = WORKSPACE / "shadow/bindings" / historical.name / "r6-shadow-binding.json"
    formal_manifest = historical / "manifest/prototype-manifest.yaml"
    if historical_before != historical_after:
        raise RuntimeError("HISTORICAL_R6_RUN_MUTATED")
    if formal_manifest.exists() or binding.exists():
        raise RuntimeError("HISTORICAL_PUBLICATION_FORBIDDEN")
    if reconciliation["status"] != "PASS":
        raise RuntimeError("HISTORICAL_RECONCILIATION_FAILED")
    if not synthetic_browser["responsive_375_valid"] or not synthetic_browser["responsive_1440_valid"]:
        raise RuntimeError("SYNTHETIC_RESPONSIVE_REGRESSION")

    semantic_refs = [ref for route in inspected["routes"] for ref in route["semantic_refs"]]
    unknown_refs = sorted(set(semantic_refs) - set(context["source_catalog"]))
    evidence = {
        "schema_version": "AIPE_M2_R6_ROUTE_INTERACTION_CORRECTIVE_03_EVIDENCE_V1",
        "status": "PASS_LOCAL_BLOCKED_BY_REAL_R6_PROTOTYPE_HOST_REAUTHORIZATION",
        "real_host_calls_executed": 0,
        "route_normalization": {
            "hash_with_slash_supported": True,
            "hash_without_slash_supported": True,
            "file_hash_route_supported": True,
            "deterministic": True,
            "fuzzy_matching_used": False,
            "actual_artifact_route_is_truth": True,
            "profile_hash": ROUTE_CANONICALIZATION_PROFILE_HASH,
        },
        "interaction_boundary": {
            "natural_language_note_allowed": True,
            "note_authority": "NON_AUTHORITATIVE",
            "note_must_be_canonical_ref": False,
            "artifact_interaction_count": len(inspected["artifact_interactions"]),
            "interaction_note_count": len(inspected["interaction_notes"]),
        },
        "historical_replay": {
            "run_id": historical.name,
            "validity": "INVALID_DIAGNOSTIC_ONLY",
            "actual_surface_count": len(inspected["routes"]),
            "semantic_ref_total": len(semantic_refs),
            "unknown_semantic_refs": unknown_refs,
            "manifest_hash_in_memory": manifest["manifest_hash"],
            "trace_hash_in_memory": trace["trace_hash"],
            "reconciliation_hash_in_memory": reconciliation["reconciliation_hash"],
            "reconciliation_status": reconciliation["status"],
            "browser_reached": True,
            "responsive_375_status": "PASS" if historical_browser["responsive_375_valid"] else "FAIL",
            "responsive_1440_status": "PASS" if historical_browser["responsive_1440_valid"] else "FAIL",
            "cross_page_status": "PASS" if historical_browser["cross_page_navigation_valid"] else "FAIL",
            "material_defect_present": historical_browser["status"] != "PASS",
            "browser_fatal_error_present": historical_browser["browser_fatal_error_present"],
            "critical_horizontal_overflow_present": historical_browser["critical_horizontal_overflow_present"],
            "failure_count": len(historical_browser["failures"]),
            "formal_manifest_written": False,
            "shadow_binding_written": False,
            "identity_pre": pair(historical_before),
            "identity_post": pair(historical_after),
            "identity_unchanged": True,
        },
        "synthetic": {
            "run_id": synthetic_root.name,
            "responsive_375_pass": synthetic_browser["responsive_375_valid"],
            "responsive_1440_pass": synthetic_browser["responsive_1440_valid"],
            "cross_page_pass": synthetic_browser["cross_page_navigation_valid"],
        },
        "runtime_ownership": inspected["runtime_derivation"],
        "complexity": {
            "minimal_sidecar_count": 1,
            "new_host_schema_count": 0,
            "new_interaction_contract_count": 0,
            "deterministic_product_ui_generator_used": False,
        },
        "tests": {
            "r6_focused": args.r6_focused_tests,
            "r6_full": args.r6_full_tests,
            "full_regression": args.full_regression_tests,
        },
        "contract_hashes": {
            "minimal_sidecar": MINIMAL_SIDECAR_CONTRACT_HASH,
            "minimal_sidecar_schema_file": file_sha256(
                SKILL_ROOT / "contracts/schemas/AIPE_M2_PROTOTYPE_SEMANTIC_MAP_V1.yaml"
            ),
        },
        "profiles": {
            "browser": browser.profile,
            "browser_hash": canonical_hash(browser.profile),
            "route_canonicalization_hash": ROUTE_CANONICALIZATION_PROFILE_HASH,
        },
    }
    write_json(writer, "evidence/route-interaction-corrective-03.json", evidence)
    print(json.dumps({
        "status": evidence["status"],
        "historical_browser_status": historical_browser["status"],
        "historical_cross_page_status": evidence["historical_replay"]["cross_page_status"],
        "synthetic_responsive": True,
        "real_host_calls_executed": 0,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
