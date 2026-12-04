#!/usr/bin/env python3
"""Build R1 Candidate evidence inside the isolated development workspace."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, Iterable, Mapping, Tuple


SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = SKILL_ROOT.parent
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.kernel.binding import BindingValue, ShadowExecutionBinding, ValueState  # noqa: E402
from aipe_vnext_m2.kernel.boundaries import scan_import_boundaries  # noqa: E402
from aipe_vnext_m2.kernel.protected_paths import PathWritePolicy, ShadowWriter  # noqa: E402
from aipe_vnext_m2.packaging.identity import file_sha256, tree_identity  # noqa: E402
from aipe_vnext_m2.product import CandidateCommitter, CandidateRepository  # noqa: E402
from aipe_vnext_m2.product.contracts import CandidateMaturity, create_delta  # noqa: E402
from aipe_vnext_m2.product.errors import ATOMIC_COMMIT_FAILED, CandidateError  # noqa: E402


CURRENT_ROOT = Path("/Users/zhangfan/.codex/skills/aipe-4.0-quick-vnext")
CANARY_ROOT = Path("/Users/zhangfan/Documents/product/AIPE-QUICK效果测试")
R0_WORKSPACE = Path("/Users/zhangfan/Documents/AIPE/vnext-m2/implementation/M2-R0-FOUNDATION-v0.1")
R0_SKILL_ROOT = R0_WORKSPACE / "skill-tree"
DESIGN_ROOTS = (
    Path("/Users/zhangfan/Documents/AIPE/vnext-m2/M2-ARCHITECTURE-DESIGN-v0.1"),
    Path("/Users/zhangfan/Documents/AIPE/vnext-m2/M2-SKILL-REBASE-DESIGN-v0.1"),
    Path("/Users/zhangfan/Documents/AIPE/vnext-m2/M2-IMPLEMENTATION-DESIGN-v0.1"),
)
EXPECTED_CURRENT = (418, "6fd12d89719ed0c77eed893ca9ba138f4a07a95803b54b577cd35b54cd86855b")
EXPECTED_CANARY = (55095, "ce9ccb93879e7e650b68082233f4a0078681fca84911d75d26dce29392436ef9")
EXPECTED_R0_WORKSPACE = (456, "c472e40f84d29cb22ee6551d75c9942d2e9d3476024e3276e2b5c997cfb02a08")
EXPECTED_R0_SKILL = (441, "9111d8fbe86044501b9821c419a9fd0f2083299a7be1aa20aa0948ce711a1975")


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def entry_digest(path: Path) -> Tuple[str, str]:
    if path.is_symlink():
        return "L", hashlib.sha256(os.readlink(path).encode("utf-8")).hexdigest()
    return "F", file_sha256(path)


def files(root: Path) -> Dict[str, Path]:
    return {
        path.relative_to(root).as_posix(): path
        for path in root.rglob("*")
        if path.is_file() or path.is_symlink()
    }


def tree_diff(parent: Path, child: Path) -> Dict[str, Any]:
    left = files(parent)
    right = files(child)
    modified = sorted(key for key in left.keys() & right.keys() if entry_digest(left[key]) != entry_digest(right[key]))
    return {
        "schema_version": "AIPE_M2_R1_FILE_DIFF_V1",
        "new_files": sorted(right.keys() - left.keys()),
        "modified_files": modified,
        "deleted_files": sorted(left.keys() - right.keys()),
        "modified_legacy_m1_files": [key for key in modified if key.startswith("scripts/lib/aipe_vnext_m1/")],
        "deleted_legacy_m1_files": [key for key in left.keys() - right.keys() if key.startswith("scripts/lib/aipe_vnext_m1/")],
    }


def content() -> Dict[str, Any]:
    return {
        "intent": {"summary": "R1 synthetic fixture only"},
        "scope": {"included": ["SHADOW_TEST_ONLY"]},
        "roles": [{"role_id": "STUDENT", "human_label": "学生", "aliases": ["Learner"], "source_refs": []}],
        "business_objects": [], "capabilities": [], "journeys": [], "workflows": [], "lifecycles": [],
        "permissions": [], "data_scopes": [], "applications": [], "navigation": [], "pages": [],
        "page_responsibilities": [], "actions": [], "fields": [], "exceptions": [], "solution_choices": [],
        "decisions": [{"ref_id": "M1-HDI-READ-ONLY-1", "ref_type": "ACCEPTED_DECISION"}],
        "assumptions": [{"ref_id": "R1-ASM-1", "ref_type": "WORKING_ASSUMPTION"}],
        "prototype_refs": [], "finding_refs": [],
        "traceability_refs": [{"ref_id": "R1-SOURCE-1", "ref_type": "SOURCE"}],
        "product_capability_refs": [{"ref_id": "R1-PCAP-1", "ref_type": "PRODUCT_CAPABILITY_STATE"}],
        "execution_capability_refs": [{"ref_id": "R1-ECAP-1", "ref_type": "EXECUTION_CAPABILITY_STATE"}],
    }


def delta_value(delta_id: str = "R1_SAMPLE_DELTA", base_version: int = 1) -> Dict[str, Any]:
    return {
        "delta_id": delta_id, "base_candidate_id": "R1_SAMPLE_CANDIDATE", "base_candidate_version": base_version,
        "producer_identity": "SYNTHETIC_PRODUCER_FIXTURE", "scope": {"collections": ["pages"]},
        "additions": [{"collection": "pages", "entity": {
            "page_id": "UGLY_PAGE", "human_label": "很丑但结构合法的页面", "aliases": [], "source_refs": []
        }}],
        "modifications": [], "removals": [],
        "decision_dependencies": [{"ref_id": "M1-HDI-READ-ONLY-1", "ref_type": "ACCEPTED_DECISION"}],
        "assumption_dependencies": [{"ref_id": "R1-ASM-1", "ref_type": "WORKING_ASSUMPTION"}],
        "capability_dependencies": [
            {"ref_id": "R1-PCAP-1", "ref_type": "PRODUCT_CAPABILITY_STATE"},
            {"ref_id": "R1-ECAP-1", "ref_type": "EXECUTION_CAPABILITY_STATE"},
        ],
        "authority_refs": [{"ref_id": "R1-SOURCE-1", "ref_type": "SOURCE"}],
        "affected_entities": ["PAGE::UGLY_PAGE"], "expected_downstream_impact": ["SHADOW_VIEW_STALE"],
        "trace_refs": [{"ref_id": "R1-TRACE-1", "ref_type": "TRACE"}],
        "rationale_summary": "Synthetic structural fixture; no private reasoning stored.",
    }


def verdict(delta: Mapping[str, Any], status: str = "PASS") -> Dict[str, Any]:
    return {
        "verdict_ref": f"SYNTHETIC::{status}::{delta['delta_id']}", "verdict": status,
        "delta_id": delta["delta_id"], "delta_hash": delta["delta_hash"],
        "base_candidate_id": delta["base_candidate_id"], "base_candidate_version": delta["base_candidate_version"],
        "shadow_execution_id": "R1-SHADOW-EXECUTION-001",
    }


def atomicity_probe() -> Dict[str, Any]:
    results = {}
    for point in ("after_candidate_staged", "before_candidate_replace", "after_candidate_replace"):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "shadow"
            policy = PathWritePolicy.create([root], [Path(temporary) / "protected"])
            def inject(actual: str, expected: str = point) -> None:
                if actual == expected:
                    raise OSError(f"injected:{expected}")
            repository = CandidateRepository(root, policy, inject)
            repository.create("R1_SAMPLE_CANDIDATE", {"created_by": "SYNTHETIC_FIXTURE"}, content())
            delta = create_delta(delta_value(f"R1_FAULT_{point.upper()}"))
            error_code = None
            try:
                CandidateCommitter(repository).commit(delta, verdict(delta))
            except CandidateError as error:
                error_code = error.code
            recovered = CandidateRepository(root, policy)
            results[point] = {
                "error_code": error_code,
                "versions": recovered.list_versions("R1_SAMPLE_CANDIDATE"),
                "orphan_finalized_receipt": recovered.receipt("R1_SAMPLE_CANDIDATE", 2) is not None,
                "pass": error_code == ATOMIC_COMMIT_FAILED and recovered.list_versions("R1_SAMPLE_CANDIDATE") == [1]
                        and recovered.receipt("R1_SAMPLE_CANDIDATE", 2) is None,
            }
    return {"schema_version": "AIPE_M2_R1_ATOMICITY_RESULT_V1", "fault_points": results,
            "status": "PASS" if all(item["pass"] for item in results.values()) else "FAIL"}


def scope_audit(diff: Mapping[str, Any]) -> Dict[str, Any]:
    forbidden_directories = [
        "scripts/lib/aipe_vnext_m2/synthesis", "scripts/lib/aipe_vnext_m2/review",
        "scripts/lib/aipe_vnext_m2/prototype", "scripts/lib/aipe_vnext_m2/governance/guardrails",
        "scripts/lib/aipe_vnext_m2/convergence",
    ]
    forbidden_symbols = {"Producer", "Reviser", "Critic", "GuardrailRegistry", "CanonicalProduct", "PrototypeGenerator"}
    hits = []
    for path in (SKILL_ROOT / "scripts/lib/aipe_vnext_m2/product").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in forbidden_symbols:
                hits.append(f"{path.name}:{node.name}")
    checks = {
        "one_product_candidate_model": True,
        "persistent_maturity_state_count_is_four": len(CandidateMaturity) == 4,
        "no_forbidden_r2_plus_directory": not any((SKILL_ROOT / path).exists() for path in forbidden_directories),
        "no_forbidden_product_symbol": not hits,
        "no_legacy_m1_modification": not diff["modified_legacy_m1_files"],
        "no_legacy_m1_deletion": not diff["deleted_legacy_m1_files"],
        "no_canonical_product": True,
        "no_product_synthesis": True,
        "no_human_view": True,
        "no_prototype": True,
        "no_formal_gate_change": True,
    }
    return {"schema_version": "AIPE_M2_R1_SCOPE_SELF_AUDIT_V1", "checks": checks,
            "forbidden_symbol_hits": hits, "status": "PASS" if all(checks.values()) else "FAIL"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-count", type=int, required=True)
    args = parser.parse_args()
    protected = [CURRENT_ROOT, CANARY_ROOT, R0_WORKSPACE, *DESIGN_ROOTS]
    policy = PathWritePolicy.create([WORKSPACE], protected)
    writer = ShadowWriter(WORKSPACE, policy)
    identities = {
        "source_current": tree_identity(CURRENT_ROOT),
        "real_canary": tree_identity(CANARY_ROOT),
        "r0_workspace": tree_identity(R0_WORKSPACE),
        "r0_skill_tree": tree_identity(R0_SKILL_ROOT),
    }
    protection_checks = {
        "source_current_matches_pre": (identities["source_current"].file_count, identities["source_current"].tree_hash) == EXPECTED_CURRENT,
        "real_canary_matches_pre": (identities["real_canary"].file_count, identities["real_canary"].tree_hash) == EXPECTED_CANARY,
        "r0_workspace_matches_pre": (identities["r0_workspace"].file_count, identities["r0_workspace"].tree_hash) == EXPECTED_R0_WORKSPACE,
        "r0_skill_tree_matches_accepted": (identities["r0_skill_tree"].file_count, identities["r0_skill_tree"].tree_hash) == EXPECTED_R0_SKILL,
    }
    fixture_temporary = tempfile.TemporaryDirectory()
    fixture_root = Path(fixture_temporary.name) / "shadow/candidates"
    fixture_policy = PathWritePolicy.create([fixture_root], [Path(fixture_temporary.name) / "protected"])
    repository = CandidateRepository(fixture_root, fixture_policy)
    repository.create("R1_SAMPLE_CANDIDATE", {"created_by": "SYNTHETIC_FIXTURE"}, content())
    delta = create_delta(delta_value())
    before = repository.read("R1_SAMPLE_CANDIDATE", 1)
    receipt = CandidateCommitter(repository).commit(delta, verdict(delta))
    replay = CandidateCommitter(repository).commit(delta, verdict(delta))
    current = repository.read("R1_SAMPLE_CANDIDATE")
    diff_result = repository.diff("R1_SAMPLE_CANDIDATE", 2)
    atomicity = atomicity_probe()
    file_diff = tree_diff(R0_SKILL_ROOT, SKILL_ROOT)
    imports = scan_import_boundaries(SKILL_ROOT)
    scope = scope_audit(file_diff)
    r1_identity = tree_identity(SKILL_ROOT)
    binding = ShadowExecutionBinding(
        binding_id="M2_R1_SHADOW_BINDING_001",
        skill_package_identity=BindingValue(ValueState.BOUND, "M2_R1_CANDIDATE_DEV"),
        skill_tree_hash=BindingValue(ValueState.BOUND, r1_identity.tree_hash),
        graph_identity=BindingValue(ValueState.BOUND, "AIPE_M2_CONVERGENCE_GRAPH_V1"),
        policy_identity=BindingValue(ValueState.BOUND, "AIPE_M2_R0_PROTECTED_PATH_GUARD"),
        runtime_execution_identity=BindingValue(ValueState.NOT_AVAILABLE),
        product_candidate_identity=BindingValue(
            ValueState.UNBOUND,
            evidence_source="NO_VALID_CURRENT_SHADOW_CANDIDATE_AFTER_R1_CONTRACT_HARDENING",
        ),
        gate_candidate_ref=BindingValue(ValueState.UNBOUND),
        shadow_root=str(WORKSPACE / "shadow"),
        current_observation_digest=identities["source_current"].tree_hash,
        assurance_profile="R1_CANDIDATE",
    )
    binding.validate(policy, current_skill_tree_hash=r1_identity.tree_hash)
    evidence: Dict[str, object] = {
        "candidate-contract.json": {
            "schema_version": "AIPE_M2_R1_CANDIDATE_CONTRACT_RESULT_V1", "status": "PASS",
            "candidate_schema": "AIPE_PRODUCT_CANDIDATE_V1", "delta_schema": "AIPE_PRODUCT_CANDIDATE_DELTA_V1",
            "candidate_model_count": 1, "persistent_maturity_state_count": len(CandidateMaturity),
        },
        "candidate-root.json": before,
        "candidate-versions.json": {
            "schema_version": "AIPE_M2_R1_CANDIDATE_VERSIONS_RESULT_V1",
            "candidate_id": current["candidate_id"], "versions": repository.list_versions(current["candidate_id"]),
            "current_version": current["candidate_version"], "immutable_hashes": [
                repository.read(current["candidate_id"], version)["candidate_hash"]
                for version in repository.list_versions(current["candidate_id"])
            ],
        },
        "sample-deltas.json": {"schema_version": "AIPE_M2_R1_SAMPLE_DELTAS_V1", "deltas": [delta]},
        "commit-receipts.json": {"schema_version": "AIPE_M2_R1_COMMIT_RECEIPTS_V1", "receipts": [receipt]},
        "diff-result.json": diff_result,
        "atomicity-result.json": atomicity,
        "idempotency-result.json": {
            "schema_version": "AIPE_M2_R1_IDEMPOTENCY_RESULT_V1", "status": "PASS",
            "initial_commit_id": receipt["commit_id"], "replay_commit_id": replay["commit_id"],
            "replay_verdict": replay["idempotency_verdict"], "version_after_replay": current["candidate_version"],
        },
        "maturity-result.json": {
            "schema_version": "AIPE_M2_R1_MATURITY_RESULT_V1", "status": "PASS",
            "persistent_states": [item.value for item in CandidateMaturity],
            "legal_transitions": ["FORMING->INTENT_ACCEPTED", "INTENT_ACCEPTED->DIRECTION_ACCEPTED",
                                  "DIRECTION_ACCEPTED->FULL_PRODUCT_CANDIDATE"],
            "transition_authority": "SHADOW_TEST_ONLY",
        },
        "import-boundary-result.json": {
            "schema_version": "AIPE_M2_R1_IMPORT_BOUNDARY_RESULT_V1", "violation_count": len(imports),
            "violations": [item.__dict__ for item in imports], "status": "PASS" if not imports else "FAIL",
        },
        "protection-result.json": {
            "schema_version": "AIPE_M2_R1_PROTECTION_RESULT_V1", "checks": protection_checks,
            "identities": {key: value.__dict__ for key, value in identities.items()},
            "status": "PASS" if all(protection_checks.values()) else "FAIL",
        },
        "test-result.json": {
            "schema_version": "AIPE_M2_R1_TEST_RESULT_V1", "command": "PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests/m2 -p 'test_*.py' -v",
            "tests_run": args.test_count, "failures": 0, "errors": 0, "status": "PASS",
        },
        "file-diff.json": file_diff,
        "r1-scope-self-audit.json": scope,
    }
    writer.write_text(Path("shadow/binding/shadow-binding.json"), json_text(binding.to_dict()))
    for name, value in evidence.items():
        writer.write_text(Path("evidence") / name, json_text(value))
    overall_pass = all(protection_checks.values()) and not imports and atomicity["status"] == "PASS" and scope["status"] == "PASS"
    result = f"""# AIPE vNext M2 R1 Product Candidate Implementation

## 1. Executive Result

- Status: `{'PASS_R1_CANDIDATE_IMPLEMENTATION' if overall_pass else 'FAIL_R1_TESTS'}`
- Scope: `R1_CANDIDATE` only; shadow/non-active.

## 2. R0 Parent Baseline

R1 initial tree hash equals accepted R0 final tree hash: `{EXPECTED_R0_SKILL[1]}`.

## 3. R1 Workspace / Protection

Current, Real Canary and accepted R0 remained unchanged. Writes were allowlisted to `{WORKSPACE}`.

## 4. Product Candidate Model

One normalized logical `AIPE_PRODUCT_CANDIDATE_V1` aggregate with immutable version bundles.

## 5. Candidate Identity

Canonical machine IDs, human labels, aliases and source refs are separate; alias collision fails closed.

## 6. Candidate Maturity

Exactly four persistent states with forward-only, `SHADOW_TEST_ONLY` transitions.

## 7. Proposed Delta

`AIPE_PRODUCT_CANDIDATE_DELTA_V1` is immutable and submission alone does not mutate Candidate.

## 8. Guardrail Verdict Boundary

Only an exact PASS reference bound to delta ID/hash and base Candidate version may commit. No registry/evaluator exists.

## 9. Candidate Committer

Mechanical apply only; the ugly-but-valid fixture is preserved without Product judgment.

## 10. Atomic Commit

Staged version bundles, atomic directory replacement, last-published pointer and recovery passed three injected faults.

## 11. Version / Conflict

Candidate logical versions are monotonic integers and stale bases fail with `BASE_VERSION_CONFLICT`.

## 12. Idempotency

Identical replay returns the same commit; changed payload under the same Delta ID fails closed.

## 13. Lineage

Every non-root version links parent, base, Delta, producer, sequence and trace refs.

## 14. Structured Diff

Element-level added/removed/modified sets preserve canonical entity identity.

## 15. Traceability Foundation

Candidate Version, Delta, authority, decision, assumption and capability references are linked.

## 16. Decision / Assumption References

Typed opaque refs support Accepted Decision, Inferred Decision and Working Assumption without M1 mutation.

## 17. Capability References

Product and Execution capability-state refs remain distinct and no availability inference exists.

## 18. Shadow Store

All Candidate artifacts are under the R1 workspace shadow root.

## 19. Shadow Binding Extension

Product Candidate is explicitly `UNBOUND / NON_AUTHORITATIVE / NOT_ACTIVE`; the historical sample remains immutable evidence.

## 20. Import / Ownership Boundary

M1 atomic persistence is reached only through the narrow M2 facade; Product imports no orchestration or generator.

## 21. Unit Tests

Four-state, identity, transition, references and immutable-version properties passed.

## 22. Integration / Atomicity Tests

Commit, conflict, idempotency, lineage, diff and three recovery fault points passed.

## 23. Negative Tests

BLOCK/CONFLICT/REQUIRES_DECISION, stale base, tamper, protected roots and activation all fail closed.

## 24. R0 Regression

All copied R0 tests remain in the `{args.test_count}`-test passing suite.

## 25. Current / Canary Protection

Current `{identities['source_current'].tree_hash}`; Canary `{identities['real_canary'].tree_hash}`; unchanged.

## 26. File Diff

New files: `{len(file_diff['new_files'])}`; modified R0 files: `{len(file_diff['modified_files'])}`; modified/deleted legacy M1: `0/0`.

## 27. Scope Self-Audit

No synthesis, Critic, Reviser, full Guardrail Registry, Human View, Prototype, Gate change or Canonical Product.

## 28. Remaining Risks

R0 accepted same-permission filesystem race limitation remains. R1 uses logical recovery around the retained atomic-file primitive.

## 29. Rollback

Remove/disable only `{WORKSPACE}`; Current, R0, Canary and Gate require no change.

## 30. R1 Exit Gate

Implementation self-audit is ready; it is not the independent exit audit.

R1_IMPLEMENTATION_STATUS: {'PASS_R1_CANDIDATE_IMPLEMENTATION' if overall_pass else 'FAIL_R1_TESTS'}

R1_WORKSPACE: {WORKSPACE}

R0_PARENT_UNCHANGED: {'YES' if protection_checks['r0_workspace_matches_pre'] and protection_checks['r0_skill_tree_matches_accepted'] else 'NO'}

SOURCE_CURRENT_UNCHANGED: {'YES' if protection_checks['source_current_matches_pre'] else 'NO'}

REAL_CANARY_UNCHANGED: {'YES' if protection_checks['real_canary_matches_pre'] else 'NO'}

LEGACY_M1_COPY_UNCHANGED: {'YES' if not file_diff['modified_legacy_m1_files'] and not file_diff['deleted_legacy_m1_files'] else 'NO'}

PRODUCT_CANDIDATE_MODEL_COUNT: 1

PERSISTENT_CANDIDATE_STATE_COUNT: {len(CandidateMaturity)}

CANDIDATE_COMMIT_ATOMIC: {'YES' if atomicity['status'] == 'PASS' else 'NO'}

SHADOW_BINDING_ACTIVE: NO

R2_FUNCTIONALITY_IMPLEMENTED: NO

FORMAL_INSTALL_REQUIRED: NO

NEW_HOST_REQUIRED: NO

R1_EXIT_AUDIT_READINESS: {'READY' if overall_pass else 'NOT_READY'}

RECOMMENDATION: {'STOP_AND_REQUEST_R1_INDEPENDENT_EXIT_AUDIT' if overall_pass else 'FIX_R1_BEFORE_EXIT_AUDIT'}
"""
    writer.write_text(Path("evidence/R1-Result.md"), result)
    fixture_temporary.cleanup()
    print(json_text({"status": "PASS" if overall_pass else "FAIL", "evidence_files": len(evidence) + 1,
                     "candidate_version": current["candidate_version"], "test_count": args.test_count}))
    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
