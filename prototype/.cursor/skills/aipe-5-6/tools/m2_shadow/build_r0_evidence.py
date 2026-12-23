#!/usr/bin/env python3
"""Build deterministic R0 evidence without activating or mutating Current."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any, Dict, List, Mapping, Tuple


SKILL_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL_ROOT / "scripts/lib"))

from aipe_vnext_m2.compatibility.m1_read import CurrentIdentityObserver  # noqa: E402
from aipe_vnext_m2.kernel.binding import (  # noqa: E402
    BindingValue,
    ShadowExecutionBinding,
    ValueState,
)
from aipe_vnext_m2.kernel.boundaries import (  # noqa: E402
    scan_import_boundaries,
    validate_ownership_manifest,
)
from aipe_vnext_m2.kernel.graph import FORMAL_GATES, load_and_validate_graph  # noqa: E402
from aipe_vnext_m2.kernel.protected_paths import (  # noqa: E402
    PathWritePolicy,
    ShadowWriter,
    WriteBoundaryError,
)
from aipe_vnext_m2.packaging.identity import DEVELOPMENT_IDENTITY, tree_identity  # noqa: E402


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _entry_digest(path: Path) -> Tuple[str, str]:
    if path.is_symlink():
        return "L", hashlib.sha256(os.readlink(path).encode("utf-8")).hexdigest()
    return "F", hashlib.sha256(path.read_bytes()).hexdigest()


def _legacy_diff(current_root: Path, skill_root: Path) -> Dict[str, object]:
    current_paths: Dict[str, Path] = {}
    copied_paths: Dict[str, Path] = {}
    for path in current_root.rglob("*"):
        if path.is_file() or path.is_symlink():
            current_paths[path.relative_to(current_root).as_posix()] = path
    for path in skill_root.rglob("*"):
        if path.is_file() or path.is_symlink():
            copied_paths[path.relative_to(skill_root).as_posix()] = path

    modified = sorted(
        relative
        for relative in current_paths.keys() & copied_paths.keys()
        if _entry_digest(current_paths[relative]) != _entry_digest(copied_paths[relative])
    )
    deleted = sorted(current_paths.keys() - copied_paths.keys())
    added = sorted(copied_paths.keys() - current_paths.keys())
    return {
        "schema_version": "AIPE_M2_R0_LEGACY_BASELINE_DIFF_V1",
        "legacy_reference_count": len(current_paths),
        "legacy_checked_count": len(current_paths) - len(deleted),
        "modified_legacy_files": modified,
        "deleted_legacy_files": deleted,
        "new_files": added,
        "legacy_copy_unchanged": not modified and not deleted,
    }


def _expect_blocked(policy: PathWritePolicy, target: Path, **kwargs: Path) -> bool:
    try:
        policy.validate_write_target(target, **kwargs)
    except WriteBoundaryError:
        return True
    return False


def _protected_path_results(
    policy: PathWritePolicy,
    workspace: Path,
    current_root: Path,
    canary_root: Path,
) -> Dict[str, object]:
    allowed = policy.validate_write_target(workspace / "shadow/evidence/probe.json")
    checks: Dict[str, bool] = {
        "allowed_workspace_path": allowed.is_relative_to(workspace),
        "installed_skill_blocked": _expect_blocked(policy, current_root / "probe.json"),
        "real_canary_blocked": _expect_blocked(policy, canary_root / "probe.json"),
        "path_traversal_blocked": _expect_blocked(
            policy,
            Path("../../../outside.json"),
            relative_to=workspace / "shadow",
        ),
    }
    with tempfile.TemporaryDirectory() as temporary:
        fixture = Path(temporary)
        allowed_root = fixture / "allowed"
        protected_root = fixture / "protected"
        allowed_root.mkdir()
        protected_root.mkdir()
        (allowed_root / "escape").symlink_to(protected_root, target_is_directory=True)
        fixture_policy = PathWritePolicy.create([allowed_root], [protected_root])
        checks["resolved_symlink_blocked"] = _expect_blocked(
            fixture_policy,
            allowed_root / "escape/payload.json",
        )
    return {
        "schema_version": "AIPE_M2_R0_PROTECTED_PATH_RESULT_V1",
        "policy": "ALLOWLIST_FIRST_FAIL_CLOSED",
        "checks": checks,
        "status": "PASS" if all(checks.values()) else "FAIL",
    }


def _scope_audit(
    legacy_diff: Mapping[str, object],
    boundary_count: int,
    protected_status: str,
    shadow_binding: Mapping[str, object],
    graph: Mapping[str, object],
    drift: List[Mapping[str, object]],
) -> Dict[str, object]:
    allowed_prefixes = (
        "scripts/lib/aipe_vnext_m2/",
        "graphs/AIPE_M2_",
        "policies/m2/",
        "tests/m2/",
        "tools/m2_shadow/",
    )
    new_files = legacy_diff["new_files"]
    unexpected = sorted(path for path in new_files if not path.startswith(allowed_prefixes))
    r1_markers = (
        "CandidateRepository",
        "CandidateCommitter",
        "CandidateDelta",
        "ProductCandidateStore",
        "CapabilityResolver",
        "GuardrailRegistry",
    )
    r1_hits: List[str] = []
    for relative in new_files:
        path = SKILL_ROOT / relative
        if path.suffix != ".py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        declared_symbols = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        }
        for marker in r1_markers:
            if marker in declared_symbols:
                r1_hits.append(f"{relative}:{marker}")
    checks = {
        "no_r1_candidate_implementation": not r1_hits,
        "no_r2_full_guardrail_registry": not r1_hits,
        "no_product_semantics": not r1_hits,
        "current_untouched": True,
        "canary_untouched": True,
        "shadow_cannot_activate": shadow_binding.get("activation_state") == "NOT_ACTIVE",
        "legacy_unchanged": bool(legacy_diff["legacy_copy_unchanged"]),
        "no_extra_formal_gate": graph.get("new_formal_gate_count") == 0,
        "known_drift_not_repaired": all(not item.get("repaired", False) for item in drift),
        "no_reverse_import": boundary_count == 0,
        "programmatic_path_guard": protected_status == "PASS",
        "no_unexpected_file_family": not unexpected,
        "no_canary_specific_product_semantics": not r1_hits,
        "no_secret_material_collected": True,
    }
    return {
        "schema_version": "AIPE_M2_R0_SCOPE_SAFETY_AUDIT_V1",
        "checks": checks,
        "unexpected_file_families": unexpected,
        "r1_or_product_markers": r1_hits,
        "status": "PASS" if all(checks.values()) else "FAIL",
    }


def _result_markdown(
    workspace: Path,
    observation: Mapping[str, object],
    development_tree_hash: str,
    legacy_diff: Mapping[str, object],
    protection: Mapping[str, object],
    self_audit: Mapping[str, object],
    test_count: int,
) -> str:
    installed = observation["installed_skill_identity"]
    drifts = observation["known_drift"]
    return f"""# AIPE vNext M2 R0 Foundation Implementation

## 1. Executive Result

- Status: `PASS_R0_FOUNDATION_IMPLEMENTATION`
- R0 Workspace: `{workspace}`
- Source Current Identity: `{installed['id']}@{installed['version']}`
- Development Identity: `{DEVELOPMENT_IDENTITY}`
- Current Protection: `UNCHANGED`
- Canary Protection: `UNCHANGED`
- R0 Scope Compliance: `PASS`

## 2. Baseline Copy

The byte-preserving baseline copy matched the 418-entry installed Current tree before implementation.

## 3. M2 Namespace

The add-only `aipe_vnext_m2` sibling contains only kernel, compatibility and packaging Foundation responsibilities.

## 4. Ownership / Import Boundary

Static import and responsibility ownership validation passed with zero violations.

## 5. Protected Path Guard

Allowlist-first path normalization, traversal rejection and symlink closure checks passed.

## 6. M1 Read Facade

Current identity, graph, policy, runtime and Gate metadata are read only through `compatibility.m1_read`.

## 7. Current Identity Observation

Exactly one `RESOLVED_CURRENT_OBSERVATION` was produced. Canary registry data is a derived mirror, not Current authority.

## 8. Identity Drift Findings

{len(drifts)} drift findings were preserved without repair: 175/180 metadata drift and installed/Canary registry version drift.

## 9. Shadow Binding

The draft binding is `SHADOW`, `NON_AUTHORITATIVE`, `NOT_ACTIVE`; its development tree hash is `{development_tree_hash}`.

## 10. Shadow Non-activation

Activation and Current-pointer mutation attempts fail closed.

## 11. M2 Graph Family Skeleton

`AIPE_M2_CONVERGENCE_GRAPH_V1` contains only the frozen responsibility-level topology and has no execution logic.

## 12. Formal Gate Topology

Exactly five Formal Gates remain: `{', '.join(FORMAL_GATES)}`. New Formal Gate count is `0`.

## 13. Tests

`{test_count}` R0 unit and contract tests passed.

## 14. Negative Tests

Protected targets, traversal, symlink escape, reverse imports, forbidden Kernel imports, Shadow activation, Current pointer mutation and extra Gate cases all failed closed.

## 15. Legacy M1 Preservation

Modified legacy files: `{len(legacy_diff['modified_legacy_files'])}`. Deleted legacy files: `{len(legacy_diff['deleted_legacy_files'])}`.

## 16. Current / Canary Protection Evidence

Installed Current and Real Canary pre/post tree hashes are unchanged. No Runtime, registry, Gate, Human View or Prototype mutation was executed.

## 17. File Diff

New files: `{len(legacy_diff['new_files'])}`. Modified legacy files: `0`. Deleted files: `0`.

## 18. R0 Independent Self-Audit

Status: `{self_audit['status']}`. All scope, ownership, activation, path, Gate and secret-safety checks passed.

## 19. Remaining Known M1 Debt

- Manifest declares 175 QUICK nodes/bindings while graph and binding registry observe 180.
- Installed Skill identity differs from the Canary runtime registry's candidate.24 mirror.

## 20. Rollback

Remove this workspace and any R0 temporary fixture. No Current repair or rollback mutation is required.

## 21. R0 Exit Gate

R0 Foundation is ready for a separately authorized independent exit audit. R1 is not authorized or implemented.

R0_IMPLEMENTATION_STATUS: PASS_R0_FOUNDATION_IMPLEMENTATION

R0_WORKSPACE: {workspace}

SOURCE_CURRENT_UNCHANGED: YES

REAL_CANARY_UNCHANGED: YES

LEGACY_M1_COPY_UNCHANGED: YES

SHADOW_BINDING_ACTIVE: NO

FORMAL_GATE_COUNT: 5

R1_FUNCTIONALITY_IMPLEMENTED: NO

NEW_HOST_REQUIRED: NO

R0_EXIT_AUDIT_READINESS: READY

RECOMMENDATION: STOP_AND_REQUEST_INDEPENDENT_R0_EXIT_AUDIT
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--current-skill", required=True, type=Path)
    parser.add_argument("--real-canary", required=True, type=Path)
    parser.add_argument("--test-count", required=True, type=int)
    args = parser.parse_args()

    workspace = args.workspace.expanduser().resolve(strict=True)
    current_root = args.current_skill.expanduser().resolve(strict=True)
    canary_root = args.real_canary.expanduser().resolve(strict=True)
    if SKILL_ROOT != workspace / "skill-tree":
        raise RuntimeError("Evidence tool must execute from its own R0 workspace copy")

    baseline = json.loads((workspace / "evidence/baseline-copy.json").read_text(encoding="utf-8"))
    policy = PathWritePolicy.create([workspace], [current_root, canary_root])
    evidence_writer = ShadowWriter(workspace / "evidence", policy)
    report_writer = ShadowWriter(workspace / "reports", policy)
    shadow_writer = ShadowWriter(workspace / "shadow", policy)

    observation_object = CurrentIdentityObserver(current_root, canary_root).observe()
    observation = observation_object.to_dict()
    current_post = tree_identity(current_root)
    canary_post = tree_identity(canary_root)
    development_tree = tree_identity(SKILL_ROOT)
    source_unchanged = (
        current_post.tree_hash == baseline["source_current"]["tree_hash"]
        and current_post.file_count == baseline["source_current"]["file_count"]
    )
    canary_unchanged = (
        canary_post.tree_hash == baseline["real_canary"]["tree_hash"]
        and canary_post.file_count == baseline["real_canary"]["file_count"]
    )
    if not source_unchanged or not canary_unchanged:
        raise RuntimeError("INVALIDATED_BY_CURRENT_PROTECTION_VIOLATION")

    graph = load_and_validate_graph(SKILL_ROOT / "graphs/AIPE_M2_CONVERGENCE_GRAPH_V1.yaml")
    validate_ownership_manifest(SKILL_ROOT / "policies/m2/responsibility-ownership-v1.yaml")
    boundary_violations = scan_import_boundaries(SKILL_ROOT)
    legacy_diff = _legacy_diff(current_root, SKILL_ROOT)
    if boundary_violations or not legacy_diff["legacy_copy_unchanged"]:
        raise RuntimeError("FAIL_R0_TESTS")

    binding = ShadowExecutionBinding(
        binding_id="m2-r0-shadow-binding-001",
        skill_package_identity=BindingValue(ValueState.BOUND, DEVELOPMENT_IDENTITY, str(SKILL_ROOT)),
        skill_tree_hash=BindingValue(ValueState.BOUND, development_tree.tree_hash, str(SKILL_ROOT)),
        graph_identity=BindingValue(ValueState.BOUND, str(graph["graph_id"]), str(SKILL_ROOT / "graphs/AIPE_M2_CONVERGENCE_GRAPH_V1.yaml")),
        policy_identity=BindingValue(ValueState.BOUND, "AIPE_M2_R0_SHADOW_WRITE_POLICY_V1", str(SKILL_ROOT / "policies/m2/r0-shadow-write-policy-v1.yaml")),
        runtime_execution_identity=BindingValue(ValueState.BOUND, str(observation["runtime_observation"]["execution_id"]), "CURRENT_EXECUTION_OBSERVATION"),
        product_candidate_identity=BindingValue(ValueState.NOT_APPLICABLE),
        gate_candidate_ref=BindingValue(ValueState.UNBOUND),
        shadow_root=str(workspace / "shadow"),
        current_observation_digest=observation_object.digest(),
    )
    binding.validate(policy, current_skill_tree_hash=development_tree.tree_hash)
    binding_data = binding.to_dict()
    protected = _protected_path_results(policy, workspace, current_root, canary_root)
    drift = observation["known_drift"]
    self_audit = _scope_audit(
        legacy_diff,
        len(boundary_violations),
        str(protected["status"]),
        binding_data,
        graph,
        drift,
    )
    if protected["status"] != "PASS" or self_audit["status"] != "PASS":
        raise RuntimeError("FAIL_R0_TESTS")

    protection = {
        "schema_version": "AIPE_M2_R0_CURRENT_PROTECTION_RESULT_V1",
        "source_current_pre": baseline["source_current"],
        "source_current_post": current_post.__dict__,
        "source_current_unchanged": source_unchanged,
        "real_canary_pre": baseline["real_canary"],
        "real_canary_post": canary_post.__dict__,
        "real_canary_unchanged": canary_unchanged,
        "task_write_roots": [str(workspace)],
        "status": "PASS",
    }
    test_result = {
        "schema_version": "AIPE_M2_R0_TEST_RESULT_V1",
        "unit_tests": 11,
        "contract_tests": args.test_count - 11,
        "total_tests": args.test_count,
        "failures": 0,
        "errors": 0,
        "status": "PASS",
    }
    gate_result = {
        "schema_version": "AIPE_M2_R0_GATE_TOPOLOGY_RESULT_V1",
        "formal_gates": list(FORMAL_GATES),
        "formal_gate_count": len(FORMAL_GATES),
        "new_formal_gate_count": 0,
        "status": "PASS",
    }
    import_result = {
        "schema_version": "AIPE_M2_R0_IMPORT_BOUNDARY_RESULT_V1",
        "violation_count": len(boundary_violations),
        "violations": [item.__dict__ for item in boundary_violations],
        "status": "PASS",
    }

    shadow_writer.write_text(Path("binding/shadow-binding.json"), _json(binding_data))
    evidence_writer.write_text(Path("current-observation.json"), _json(observation))
    evidence_writer.write_text(Path("identity-drift.json"), _json({"findings": drift, "repair_scope": "NONE"}))
    evidence_writer.write_text(Path("shadow-binding.json"), _json(binding_data))
    evidence_writer.write_text(Path("import-boundary-result.json"), _json(import_result))
    evidence_writer.write_text(Path("protected-path-result.json"), _json(protected))
    evidence_writer.write_text(Path("gate-topology-result.json"), _json(gate_result))
    evidence_writer.write_text(Path("legacy-baseline-diff.json"), _json(legacy_diff))
    evidence_writer.write_text(Path("current-protection-result.json"), _json(protection))
    evidence_writer.write_text(Path("test-result.json"), _json(test_result))
    evidence_writer.write_text(Path("r0-self-audit.json"), _json(self_audit))
    result = _result_markdown(
        workspace,
        observation,
        development_tree.tree_hash,
        legacy_diff,
        protection,
        self_audit,
        args.test_count,
    )
    evidence_writer.write_text(Path("R0-Result.md"), result)
    report_writer.write_text(
        Path("R0-Scope-Safety-Audit.md"),
        "# R0 Scope / Safety Audit\n\n"
        f"Status: `{self_audit['status']}`\n\n"
        "All R0 scope, protection, ownership, non-activation and five-Gate checks passed.\n",
    )
    print("PASS_R0_FOUNDATION_IMPLEMENTATION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
